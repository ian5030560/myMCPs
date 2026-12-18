# Long audio: compress first, split only for transcription, never for listening

Vendors cap a request by size (Gemini 20 MB inline and 9.5 hours per prompt through its Files API, OpenAI transcription 25 MB per file). Both audio tools first convert the input to mono 16 kHz 32 kbps mp3, which fits most recordings in one request (about 1.4 hours inline for Gemini, 1.7 hours for OpenAI). Transcription splits into chunks only when the compressed file is still over the vendor's size limit, cutting in the middle of the longest silence near each target length (a cut at a silence's edge is where a word's soft end is, and loses it) and shifting segment times back onto the original recording. Listening never splits: it sends the whole compressed file, uploads it through Gemini's Files API when it is over the inline limit, and otherwise fails with an error that tells the agent how to split the work itself, because only the agent knows whether its question survives being split.

## Considered Options

- **Fixed-length chunks**: simplest, but cut words and sentences in half, which vendors warn lowers accuracy.
- **Overlapping chunks with deduplication**: the most accurate merge, but needs fuzzy matching of the overlap and has lost audio silently in other projects when one half was rejected.
- **Always split at silence, then compress each chunk**: handles duration limits, but turns every ordinary recording into several requests and breaks the model's context, while the limits found in the vendors' documentation are about size.
- **Map-reduce for listening** (ask each chunk, then merge the answers): works for summaries but answers questions that span chunks wrongly without any sign of it, and costs at least twice as much.
- **Accumulate for listening** (each chunk sees the notes from the previous ones): better than map-reduce across chunks, but runs strictly in sequence, loses early detail as the notes are compressed, and still cannot compare distant parts; the server cannot know what the notes should keep.
- **Transcribe, then answer from the text**: cheaper per question, but loses tone, speakers, music and other sounds; the agent can already do it with `transcribe_audio`.

## Consequences

- An agent with audio longer than the listening limit gets an error that names two ways forward: work through the recording in order with `start`/`end`, carrying its notes into each next `prompt`, or transcribe it first.
- A duration limit is added to a vendor only after manual testing confirms it. Manual testing found one: Gemini's transcription model takes 1 hour per request, and 30 minutes when word times are asked for, which is shorter than the 20 MB size limit allows (83 minutes), so a chunk may not be longer than the tighter of the size and duration limits (`.scratch/audio-manual-findings/issues/01-gemini-transcribe-token-limit.md`). A rejected chunk is always reported, never dropped.

## Update (2026-11-29): no fixed listening limit for Gemini

The 9.5 hours per prompt written above turned out to be wrong, and any fixed number would be: how many hours fit in one prompt depends on the model (tokens per second of audio differ between generations) and on the content. A real run sent 9.4 hours to `gemini/gemini-3.8-flash`, past the tool's own check, and the provider refused it at 1,110,766 tokens against a limit of 1,048,576 (about 32.8 tokens per second, not the 25 the documentation gives); 8.6 hours was accepted (audio-manual-findings 07).

Gemini therefore has no listening duration limit in `audio/limits.py`, and the decision to give the agent two ways forward stands: when the provider says the recording is too long, `listen_audio` keeps its words and appends them. The field and the check before the model call stay for a vendor that really has a fixed limit. The transcription limits above are unchanged, because the splitting needs a duration to cut at.

## Update (2026-12-17): an oversized recording is sent when there is no Files API

The decision above says listening "otherwise fails" when a recording is over the inline limit and cannot be uploaded. ADR 0009 changes that: the recording is sent inline anyway, as video already did, and only when the vendor then returns an error does the agent get the size, the listed limit and the two ways forward, worded conditionally. Never splitting, and the two ways forward for a recording that is too long, are unchanged.

## Update (2026-12-18): both audio tools run as jobs

ADR 0010 makes `transcribe_audio` and `listen_audio` answer at once with a job id. Compressing first, splitting only for transcription and never splitting a question are unchanged; they now happen inside the job.
