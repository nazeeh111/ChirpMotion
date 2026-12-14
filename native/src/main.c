/* Original ChirpMotion native CLI, MIT. */
#include "chirpmotion.h"
#include "version.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>

static void usage(FILE *file) {
    fputs("Usage: chirpmotion-native --input FILE --output NEW_DIRECTORY [options]\n"
          "       chirpmotion-native --help | --version\n\n"
          "  --mode up|alternating     successive 961-sample sweeps (default up)\n"
          "  --channel 1|2            required for stereo PCM16 WAVE\n"
          "  --start-sample N         one-based known start; otherwise global alignment\n"
          "  --fft-length N           power of two, 1024..65536 (default 16384)\n"
          "  --details                v2 screen reasons, timing and separate sub-bin estimates\n"
          "  --spectra-csv            also stream full 0..1500 Hz spectra\n"
          "  --max-output-bytes N     total CSV/JSON cap, 1..536870912\n"
          "Input: seekable mono PCM16LE or classic PCM16 WAVE, 48000 Hz, <=1 GiB.\n"
          "Paths are relative to the working directory. The output parent must exist;\n"
          "the output directory must be new. No recording device is opened.\n\n"
          "Read summary.json for settings and cycles.csv for each sweep's quality.\n"
          "Quality is an uncalibrated screen: usable, ambiguous, or no_signal.\n"
          "Ambiguous/no_signal rows have null delay and path; available peaks remain.\n"
          "Units: peak Hz, delay seconds, relative acoustic path metres.\n"
          "These paths are not calibrated object distances or gesture labels.\n\n"
          "Exit 0: complete files, including screened-out sweeps.\n"
          "Exit 1: input, analysis or output failure; inspect the error and any INCOMPLETE.txt.\n"
          "Exit 2: missing, repeated or invalid command-line option.\n",file);
}
static int integer(const char *text,uint64_t *value) {
    if (!text || !*text) return -1;
    for (const char *p=text;*p;++p) if (*p<'0' || *p>'9') return -1;
    errno=0; char *end; unsigned long long parsed=strtoull(text,&end,10);
    if (errno==ERANGE || *end || parsed>UINT64_MAX) return -1;
    *value=(uint64_t)parsed; return 0;
}
int main(int argc,char **argv) {
    CMOptions options=cm_default_options(); const char *input=NULL,*output=NULL;
    unsigned seen=0;
    for (int i=1;i<argc;++i) {
        const char *flag=argv[i]; unsigned bit=0;
        if (strcmp(flag,"--help")==0) { if (argc!=2) goto invalid; usage(stdout); return 0; }
        if (strcmp(flag,"--version")==0) {
            if (argc!=2) goto invalid;
            return printf("chirpmotion-native %s\n",CM_VERSION)<0 || fflush(stdout)!=0 ? 1 : 0;
        }
        if (strcmp(flag,"--input")==0) bit=1;
        else if (strcmp(flag,"--output")==0) bit=2;
        else if (strcmp(flag,"--mode")==0) bit=4;
        else if (strcmp(flag,"--channel")==0) bit=8;
        else if (strcmp(flag,"--start-sample")==0) bit=16;
        else if (strcmp(flag,"--fft-length")==0) bit=32;
        else if (strcmp(flag,"--spectra-csv")==0) bit=64;
        else if (strcmp(flag,"--max-output-bytes")==0) bit=128;
        else if (strcmp(flag,"--details")==0) bit=256;
        else goto invalid;
        if (seen & bit) goto invalid;
        seen|=bit;
        if (bit==256) continue;
        if (bit==64) { options.spectra=1; continue; }
        if (++i==argc) goto invalid;
        const char *value=argv[i]; uint64_t number=0;
        if (bit==1) input=value;
        else if (bit==2) output=value;
        else if (bit==4) {
            if (strcmp(value,"up")==0) options.alternating=0;
            else if (strcmp(value,"alternating")==0) options.alternating=1;
            else goto invalid;
        } else {
            if (integer(value,&number)!=0) goto invalid;
            if (bit==8) { if (number<1 || number>2) goto invalid; options.channel=(unsigned)number; }
            else if (bit==16) { if (!number) goto invalid; options.start_sample=number; }
            else if (bit==32) { if (number>65536) goto invalid; options.fft_length=(size_t)number; }
            else options.max_output_bytes=number;
        }
    }
    if (!input || !*input || !output || !*output) goto invalid;
    CMError error={{0}}; CMReport report; CMDetails details;
    int detailed=(seen & 256)!=0;
    int status=detailed ? cm_analyze_detailed(input,output,&options,&report,&details,&error)
                        : cm_analyze_with_outcomes(input,output,&options,&report,&details.outcomes,&error);
    if (status!=0) {
        fprintf(stderr,"error: %s\n",error.message); return 1;
    }
    CMOutcomeCounts outcomes=details.outcomes;
    uint64_t sweeps=outcomes.usable+outcomes.ambiguous+outcomes.no_signal;
    uint64_t withheld=outcomes.ambiguous+outcomes.no_signal;
    if (printf("Complete: %llu cycle%s, %llu sweep%s.\n"
               "Quality: %llu usable, %llu ambiguous, %llu no_signal.\n",
               (unsigned long long)report.cycles,report.cycles==1 ? "" : "s",
               (unsigned long long)sweeps,sweeps==1 ? "" : "s",
               (unsigned long long)outcomes.usable,(unsigned long long)outcomes.ambiguous,
               (unsigned long long)outcomes.no_signal)<0) return 1;
    if (outcomes.usable==0) {
        if (fputs("All derived delays and paths withheld; output files are complete.\n",stdout)==EOF) return 1;
    } else if (printf("Derived delays and paths: %llu available, %llu withheld.\n",
                      (unsigned long long)outcomes.usable,(unsigned long long)withheld)<0) return 1;
    if (detailed) {
        if (printf("Screen flags (can overlap): %llu low edge, %llu high edge, %llu strong competitor, "
                   "%llu second maximum, %llu high background.\n"
                   "Sub-bin estimates: %llu. Discarded %llu leading and %llu trailing samples.\n",
                   (unsigned long long)details.low_edge,(unsigned long long)details.high_edge,
                   (unsigned long long)details.strong_competitor,(unsigned long long)details.second_maximum,
                   (unsigned long long)details.high_background,(unsigned long long)details.refined,
                   (unsigned long long)report.prefix_samples,(unsigned long long)report.suffix_samples)<0) return 1;
        if (!options.start_sample &&
            printf("Normalized match: %.6f selected, %.6f global maximum.\n",
                   details.selected_alignment_score,report.alignment_score)<0) return 1;
        if (details.low_edge && !options.start_sample &&
            fputs("Automatic alignment can absorb arrival delay. Check against an independently known start.\n",stdout)==EOF) return 1;
    }
    if (printf("Start sample %llu; processing heap peak %zu bytes.\n",
               (unsigned long long)report.start_sample,
               report.peak_heap_bytes)<0 || fflush(stdout)!=0) return 1;
    if (printf("Summary: %s/summary.json\nMeasurements: %s/cycles.csv\n",output,output)<0) return 1;
    if (options.spectra && printf("Spectra: %s/spectra.csv\n",output)<0) return 1;
    if (fputs("Read per-sweep quality before using a path; ambiguous/no_signal paths are null.\n",stdout)==EOF || fflush(stdout)!=0) return 1;
    return 0;
invalid:
    fputs("error: missing, repeated or invalid option\n",stderr); usage(stderr); return 2;
}
