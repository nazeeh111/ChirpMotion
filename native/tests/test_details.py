"""Generated stationary waveforms, independent DFT checks and v1/v2 contract tests."""
import cmath
import collections
import csv
import json
import math
from pathlib import Path
import random
import statistics
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

BINARY = str(Path(sys.argv.pop(1)).resolve())
RATE = 48000
LENGTH = 961


def carrier(j, hz, down=False, shift_window=False):
    t = j / RATE
    u = t - hz / 300000
    phase = 23000*u - 150000*u*u if down else 17000*u + 150000*u*u
    x = u if shift_window else t
    return math.cos(math.tau * phase) * (.5 - .5*math.cos(math.pi*100*x)) if x >= 0 else 0.


def sweep(hz, down=False, **options):
    return struct.pack('<961h', *(round(12000*carrier(j, hz, down, **options)) for j in range(LENGTH)))


def interpolate(raw, peak, length):
    """Evaluate only three DFT terms directly, without the native FFT."""
    mixed = [v * carrier(j, 0) for j, v in enumerate(struct.unpack('<961h', raw))]
    k = round(peak * length / RATE)
    bins = [abs(sum(x * cmath.exp(-1j * math.tau * n * i / length) for n, x in enumerate(mixed)))
            for i in (k-1, k, k+1)]

    def vertex(a, b, c):
        return (k + (a-c) / (2*(a-2*b+c))) * RATE / length

    return vertex(*map(math.log, bins)), vertex(*bins)


class DetailedResults(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def analyze(self, name, raw, *args, start=True, details=True):
        source = self.root / (name + '.pcm')
        source.write_bytes(raw)
        out = self.root / name
        command = [BINARY, '--input', source, '--output', out, *args]
        if start:
            command += ['--start-sample', '1']
        if details:
            command.append('--details')
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(source.read_bytes(), raw)
        report = json.loads((out / 'summary.json').read_text())
        self.assertEqual(report['format'], 'chirpmotion.native/v2' if details else 'chirpmotion.native/v1')
        with (out / 'cycles.csv').open() as stream:
            rows = list(csv.DictReader(stream))
        return report, rows

    def test_stationary_tones_and_small_fft_alternative(self):
        rng = random.Random(18675)
        truth = [300, 317.3, 512.23, 620.88, 900.5, 1277.1] + [rng.uniform(220., 1280.) for _ in range(114)]
        raw = b''.join(sweep(f, down) for f in truth for down in (False, True))
        for length, bound in ((1024, .5), (2048, .3), (16384, .05), (65536, .05)):
            report, rows = self.analyze(str(length), raw, '--fft-length', str(length), '--mode', 'alternating')
            self.assertEqual(len(rows), 240)
            self.assertEqual(report['refinement']['estimated_sweeps'], 240)
            self.assertIsNone(report['selected_alignment_score'])
            errors, raw_errors = [], []
            for i, row in enumerate(rows):
                self.assertEqual(row['refinement'], 'estimated')
                hz = float(row['refined_peak_hz'])
                errors.append(abs(hz - truth[i//2]))
                peak = float(row['peak_hz'])
                raw_errors.append(abs(peak - truth[i//2]))
                self.assertLess(abs(hz - peak), .5 * RATE / length)
                self.assertAlmostEqual(float(row['refined_delay_seconds']), hz/300000.)
                self.assertAlmostEqual(float(row['refined_path_meters']), hz/300000.*340.)
            p95 = sorted(errors)[math.ceil(.95 * len(rows))-1]
            self.assertLess(p95, bound)
            self.assertLess(statistics.median(errors), statistics.median(raw_errors))
            print(f'FFT {length}, {len(rows)} ideal sweeps. Median error in Hz '
                  f'{statistics.median(raw_errors):.6g} raw, {statistics.median(errors):.6g} refined. '
                  f'Refined p95 {p95:.6g}. Peak heap {report["peak_processing_heap_bytes"]} bytes.')

    def test_shifted_envelopes_against_direct_dft(self):
        beats = [301.2, 497.5, 729.4, 993.2, 1201.5]
        signals = [sweep(f, shift_window=True) for f in beats]
        _, rows = self.analyze('shifted', b''.join(signals), '--fft-length', '2048')
        logs, linear = [], []
        for row, samples, f in zip(rows, signals, beats, strict=True):
            direct, linear_hz = interpolate(samples, float(row['peak_hz']), 2048)
            self.assertAlmostEqual(float(row['refined_peak_hz']), direct, places=8)
            self.assertLess(abs(direct-f), .1)
            logs.append(abs(direct-f))
            linear.append(abs(linear_hz-f))
        print(f'Shifted window, 5 tones. Median error in Hz '
              f'{statistics.median(linear):.6g} linear and {statistics.median(logs):.6g} log magnitude.')

    def test_reasons_reconcile_and_never_promote_screened_beats(self):
        mixed = struct.pack('<961h', *(round(6000*(carrier(j, 300)+carrier(j, 850))) for j in range(LENGTH)))
        raw = sweep(300) + mixed + bytes(1922) + sweep(0) + sweep(1450)
        summary, rows = self.analyze('reasons', raw)
        legacy, old = self.analyze('plain', raw, details=False)
        self.assertEqual(legacy, {k: summary[k] for k in legacy} | {'format': legacy['format']})
        for prev, current in zip(old, rows, strict=True):
            self.assertEqual(prev, {k: current[k] for k in prev})
            if prev['quality'] != 'usable':
                self.assertEqual(current['refinement'], 'screened')
                for key in ('refined_peak_hz', 'refined_delay_seconds', 'refined_path_meters'):
                    self.assertEqual(current[key], 'null')
        self.assertEqual(summary['quality_counts'], dict(collections.Counter(r['quality'] for r in rows)))
        for key, total in summary['screen_counts'].items():
            self.assertEqual(total, sum(int(r[key]) for r in rows))
        self.assertEqual(rows[1]['strong_competitor'], '1')
        self.assertEqual(rows[1]['second_maximum'], '1')
        self.assertEqual(rows[2]['quality'], 'no_signal')
        self.assertEqual(rows[3]['low_edge'], '1')
        self.assertEqual(rows[4]['high_edge'], '1')

    def test_selected_alignment_score_after_long_silence_raw_and_wave(self):
        rng = random.Random(719)
        first = struct.pack('<961h', *(round(12000*carrier(j, 0) + rng.uniform(-800, 800))
                                      for j in range(LENGTH)))
        # The first period qualifies within 1%, but a later repetition is stronger.
        raw = bytes(64000) + first + bytes(1922) + sweep(0)
        path = self.root / 'mono.wav'
        with wave.open(str(path), 'wb') as f:
            f.setparams((1, 2, RATE, 0, 'NONE', ''))
            f.writeframes(raw)
        for name, data in (('raw', raw), ('wave', path.read_bytes())):
            summary, _ = self.analyze(name, data, start=False)
            selected = summary['selected_alignment_score']
            self.assertLess(selected, summary['alignment_score'])
            self.assertGreaterEqual(selected, .99 * summary['alignment_score'] - 1e-12)
            start = summary['start_sample'] - 1
            samples = struct.unpack_from('<961h', raw, start*2)
            model = [carrier(j, 0) for j in range(LENGTH)]
            correlation = abs(sum(x*y for x, y in zip(samples, model)))
            norm = math.sqrt(sum(x*x for x in samples) * sum(y*y for y in model))
            self.assertAlmostEqual(selected, correlation/norm, places=9)

    def test_one_count_waveform_after_full_scale_and_silence(self):
        first = struct.pack('<hh', 32767, -32768) * 1500
        quiet = struct.pack('<961h', *(round(carrier(j, 0)) for j in range(LENGTH)))
        path = self.root / 'quiet.wav'
        with wave.open(str(path), 'wb') as f:
            f.setparams((1, 2, RATE, 0, 'NONE', ''))
            f.writeframes(first + bytes(24000) + quiet)
        report, rows = self.analyze('quiet', path.read_bytes(), start=False)
        self.assertEqual(report['start_sample'], 15001)
        self.assertGreater(report['selected_alignment_score'], .8)
        self.assertEqual(rows[0]['quality'], 'ambiguous')

    def test_interpolation_cannot_move_past_the_edge_screen(self):
        report, rows = self.analyze('edges', sweep(149) + sweep(1351), '--fft-length', '4096')
        self.assertEqual(report['refinement']['estimated_sweeps'], 0)
        for row in rows:
            # The raw bins are inside the band, but the fitted vertices are outside it.
            self.assertEqual(row['quality'], 'usable')
            self.assertEqual(row['refinement'], 'unresolved')
            self.assertEqual(row['refined_path_meters'], 'null')

    def test_details_limit_and_duplicate_option(self):
        source = self.root / 'one.pcm'
        source.write_bytes(sweep(300))
        out = self.root / 'limited'
        base = [BINARY, '--input', source, '--output', out, '--start-sample', '1', '--details']
        for options, code in [(['--details'], 2), (['--max-output-bytes', '750'], 1)]:
            result = subprocess.run(base + options, capture_output=True, text=True)
            self.assertEqual(result.returncode, code)
            self.assertNotIn('Complete:', result.stdout)
            self.assertFalse((out / 'summary.json').exists())
        self.assertTrue((out / 'INCOMPLETE.txt').exists())


if __name__ == '__main__':
    unittest.main()
