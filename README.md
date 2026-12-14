# ChirpMotion

Find a beat in a recorded acoustic sweep, see why an estimate was withheld, and check the result against its spectrum. The C17 analyzer streams 48 kHz PCM16 on macOS and Linux. A separate MATLAB workflow reproduces the original experiments.

[Try the native example](#native-analysis-no-matlab-required) · [Understand a withheld path](#why-was-a-path-withheld) · [Analyze a recording](#analyze-your-recording) · [Use MATLAB](#offline-fmcw-analysis-base-matlab)

## Native analysis, no MATLAB required

On macOS or Linux with a C compiler and make. Current native source identifies as `0.1.1-dev.0`; retained recordings, plots and earlier source packages keep their original provenance.

```sh
git clone https://github.com/nazeeh111/ChirpMotion.git
cd ChirpMotion
make -C native check demo
native/build/chirpmotion-native --version
```

The demo generates new stereo PCM16 WAVE signals. One contains a known 1 ms delayed chirp, producing a beat near 300 Hz in both sweep directions; another checks automatic alignment after 137 leading samples. No microphone, MATLAB or downloaded recording is needed.

The command prints a fresh `native/build/demo.<suffix>/` directory. Open `delay/summary.json` for settings and sample counts, `delay/cycles.csv` for per-sweep measurements, or `delay/spectra.csv` for the full spectra. Each row reports a peak in Hz, delay in seconds and relative acoustic path in metres under the stated sweep model. That path is not a calibrated distance to an object. The separate `align/summary.json` should report `start_sample: 138` and `discarded_suffix_samples: 19`.

For a closer look, open **`details/cycles.csv`** in the same demo directory.
Its 2048-point FFT puts the first upward peak at **304.6875 Hz**. The neighboring
bins give **299.978 Hz** by log-quadratic interpolation. Both numbers stay in
the row, so the estimate can be compared with the original 300 Hz input.
[See how the estimate is screened](native/README.md#detailed-output).

Completion reports usable/ambiguous/no_signal totals and how many derived delays and paths are available or withheld. Counts summarize rows, not independent observations. Read the per-sweep `quality` before interpreting a path. The [current generated cycles](docs/results/native-screening-demo-cycles.csv) and [screening settings](docs/results/native-screening-demo-summary.json) preserve that evidence alongside the retained historical output below:

| Quality | What the row reports |
| --- | --- |
| `usable` | A peak passes the declared heuristic; a modeled relative delay and path are emitted. |
| `ambiguous` | A band-edge, competing-peak or background check failed; raw spectral evidence remains, but delay and path are `null`. |
| `no_signal` | The spectrum is exactly zero; peak, delay and path are `null`. |

This is uncalibrated screening, not a confidence score or physical-path validation. A completed analysis exits **0** even when every sweep is screened out. Input, analysis or output failures exit **1**; invalid command-line syntax exits **2**. Python 3 is needed only for the additional generated-signal screening tests: `python3 native/tests/test_quality.py native/build/chirpmotion-native`.

<picture>
  <source media="(max-width: 640px)" srcset="docs/presentation/screening-phone.svg">
  <img src="docs/presentation/screening.svg" alt="Two generated chirp inputs and their native beat spectra: the single-component peak is usable at 298.828125 Hz; the competing-component spectrum stays available but its delay and path are null.">
</picture>

**A peak is not yet a path.** One generated component passes the screen; competing
components retain their spectra but withhold delay and path. Both runs complete
with exit 0. These fixtures use a declared timing origin, not captured gestures
or a calibrated sensor demonstration.

[Reproduce this exact comparison](docs/presentation/README.md) · [Read the native rows](docs/presentation/data/manifest.json) · [Download the complete evidence](https://raw.githubusercontent.com/nazeeh111/ChirpMotion/f55f6e459d66029ed240ab9c0d9e455b45084ba5/docs/presentation/chirp-screening.zip) · [Use MATLAB](#offline-fmcw-analysis-base-matlab)

<details>
<summary>Inspect the original generated-demo plot</summary>

![Generated native demo: upward and downward sweeps each peak at 298.83 Hz for an expected 300 Hz beat; this is synthetic signal analysis, not hand sensing](docs/results/native-demo-result.svg)

*First cycle of the generated native demo, with each spectrum scaled to its own peak. A 300 Hz beat lands at the 298.828125 Hz FFT bin; the bin spacing is 2.9296875 Hz. These are generated signals, not captured gestures or a physical distance test. [Spectra](docs/results/native-demo-spectra.csv) · [Historical cycle output](docs/results/native-demo-cycles.csv) · [Historical settings](docs/results/native-demo-summary.json).*

</details>

## Why was a path withheld?

```sh
native/build/chirpmotion-native --input e6.pcm --mode alternating --details --output e6-report
```

This bundled recording produced 918 sweeps after automatic alignment. Only
four passed the heuristic. In `e6-report/summary.json`, **775 low-edge flags**
show how often the strongest beat was at or below 150 Hz. Check the
`low_edge` column and the discarded prefix before interpreting an individual
row. Automatic alignment can absorb arrival delay. Supply `--start-sample`
only when you know the transmitted waveform's timing origin independently.

The five flags can overlap. The [detailed guide](native/README.md#detailed-output)
explains each one, the two alignment scores and the limits of sub-bin
interpolation. The default command still writes the original v1 files.

## Analyze your recording

```sh
native/build/chirpmotion-native --input recording.wav --channel 2 \
  --mode alternating --output new-analysis
```

The supported native inputs are mono raw little-endian int16 PCM or classic PCM16 WAVE at 48 kHz. Stereo requires an explicit channel. Input and output paths are relative to the working directory; the output parent must already exist. These measurements describe spectra and relative acoustic paths; they do not classify gestures or establish calibrated object distances. See [native usage, formats and limits](native/README.md). Existing destinations are refused.

If analysis fails, read the terminal error and choose a new output directory before retrying. Failed output is marked `INCOMPLETE.txt`; a completed run has `summary.json`. Preserve incomplete output if you need to inspect the failure. For raw PCM, verify its format and sample rate first: a headerless file cannot identify its own encoding.

## Read PCM with MATLAB

To read raw PCM samples into MATLAB, run:

```matlab
samples = chirp_motion('recording.pcm');
```

`chirp_motion` forwards to the original `pcmread` function. It reads samples; use the native program above or `chirp_motion_analyze` below for spectral analysis.

## Offline FMCW analysis (base MATLAB)

Process a bundled capture into aligned sweep spectra, beat frequencies, relative delays and spectral change:

```matlab
result = chirp_motion_analyze('e6.pcm', struct('mode', 'alternating'));
imagesc(result.frameTimeSeconds, result.frequencyHz, ...
    20*log10(result.spectra(:,:,1) + eps));
axis xy; xlabel('Time (s)'); ylabel('Beat frequency (Hz)'); colorbar;
save('e6-analysis.mat', 'result');
```

Use `mode='up'` for the single-sweep experiment. The bundled `gesture.pcm` is actually **a stereo WAV file**, with a silent first channel. The new analyzer detects its header and reads it correctly with `struct('inputChannel',2)`. Raw PCM is mono little-endian int16; WAV amplitudes are normalized by `audioread`.

The analyzer generates the historical 961-sample chirps mathematically, finds a normalized correlation match, dechirps each complete sweep, and computes an FFT. It has no Signal Processing Toolbox dependency or inherited-workspace requirement. A known synchronized start can be supplied as `startSample`; automatic alignment otherwise makes delays relative to the matched arrival. Returned prefix/suffix sample counts expose truncation. Outputs are spectral measurements, **not recognized gesture labels or calibrated target positions**. See [method, synchronization and limits](docs/OFFLINE-ANALYSIS.md).

![Bundled e6 capture: uncalibrated up/down beat spectra](docs/results/e6.png)

[Inspect the exported measurements](docs/results/e6-spectra.csv). The plot shows the bundled recording, not ground-truth gesture classifications.

## Inputs and workflows

PCM input is signed 16-bit data, returned as a column of doubles without normalization. fmcw.m, fmcw_dou.m and fmcw_dou_rcv.m contain processing experiments and require Signal Processing Toolbox. Review recording paths and device parameters before use. TCPTest.m is a separate live-network experiment and is not part of offline verification.

## Verification

Run `run('tests/smoke_test.m'); run('tests/offline_test.m')` from the repository root. See [verification details](docs/VERIFICATION.md) for the tested scope and unavailable checks. The numerical implementation and bundled assets are preserved; author headers were updated under permission. The new offline analyzer is a separate supported path.

## License

The original native implementation and generated fixtures are covered by [native/LICENSE](native/LICENSE). The repository MIT license applies to the separate first-party additions and presentation. Adapted research code is used with permission to use and rebrand without author credit. These MIT terms do not relicense retained recordings.
