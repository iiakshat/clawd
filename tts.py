"""tts.py - small cute voices so the desktop pets can read their speech bubbles aloud.

One hidden PowerShell helper drives the built-in System.Speech (SAPI) synthesizer. The classic
desktop voices (Microsoft David / Zira) honour SSML <prosody pitch> but only up to about +5
semitones, which still sounds like an adult. To get properly *small* voices the helper renders
each line to PCM in memory, then plays it back faster than it was recorded (a higher sample rate
in the WAV header) - that raises pitch AND formants together (the "chipmunk" effect). The speech
is synthesized at a slower SSML rate first, so the final tempo stays natural / slightly fast.

Protocol (one line each way, tab separated):
    py -> ps   SAY <id> <playback factor> <ssml>     cancel current speech, speak this
               STOP                                  cancel current speech
               QUIT
    ps -> py   READY <name:gender|name:gender...>    installed voices
               START <id> <duration ms>              audio started
               END <id>                              audio finished / was cancelled
               ERR <id> <message>
"""
import html
import os
import queue
import re
import subprocess
import threading
import time
import unicodedata

# Per-pet voice. `prefer` = substrings of installed voice names, tried in order; then `gender`.
# pitch/rate/range/volume are SSML <prosody> values; `factor` = playback speed-up (pitch+formant shift).
# Measured on David/Zira: prosody pitch saturates around +35..40% (~+5 semitones).
VOICES = {
    # tiny cartoon creature: ~200 Hz with child-sized formants, a little fast
    "clawd":   dict(prefer=["David", "Mark"], gender="Male",
                    pitch="+40%", rate="-30%", range="high", volume="65", factor=1.65),
    # higher and sweeter: Zira lifted to ~360 Hz, melodic, unhurried
    "clawdia": dict(prefer=["Zira", "Hazel", "Susan"], gender="Female",
                    pitch="+40%", rate="-30%", range="x-high", volume="60", factor=1.5),
    # terse little robot: flat monotone, lowest of the three (~130 Hz) but still small, brisk
    "codex":   dict(prefer=["David", "Mark"], gender="Male",
                    pitch="default", rate="-5%", range="x-low", volume="65", factor=1.35),
}
MAX_CHARS = 160
_PAUSE = "\x01"   # placeholder for an ellipsis pause while cleaning

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
function Say-Line($s) { [Console]::Out.WriteLine($s); [Console]::Out.Flush() }
try {
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
    $player = New-Object System.Media.SoundPlayer
    $stdin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), (New-Object System.Text.UTF8Encoding($false)))
    $voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } |
        ForEach-Object { $_.VoiceInfo.Name + ':' + $_.VoiceInfo.Gender })
    $synth.SetOutputToNull(); $synth.Speak(' ')          # warm the engine up
} catch {
    Say-Line ("ERR`t-`t" + $_.Exception.Message); exit 1
}
$inv = [Globalization.CultureInfo]::InvariantCulture
$ascii = [Text.Encoding]::ASCII
$clock = [Diagnostics.Stopwatch]::StartNew()
$cur = $null; $endAt = 0.0; $slot = 0
Say-Line ("READY`t" + ($voices -join '|'))
$task = $stdin.ReadLineAsync()
while ($true) {
    $wait = 1000
    if ($cur -ne $null) { $wait = [int][Math]::Min(1000, [Math]::Max(0, $endAt - $clock.Elapsed.TotalMilliseconds)) }
    if (-not $task.Wait($wait)) {
        if ($cur -ne $null -and $clock.Elapsed.TotalMilliseconds -ge $endAt) { Say-Line "END`t$cur"; $cur = $null }
        continue
    }
    $line = $task.Result
    if ($line -eq $null -or $line -eq 'QUIT') { break }
    $task = $stdin.ReadLineAsync()
    $p = $line.Split("`t")
    if ($p[0] -eq 'STOP' -or $p[0] -eq 'SAY') {
        $player.Stop()
        if ($cur -ne $null) { Say-Line "END`t$cur"; $cur = $null }
    }
    if ($p[0] -ne 'SAY' -or $p.Count -lt 4) { continue }
    $id = $p[1]
    try {
        $ms = New-Object System.IO.MemoryStream
        $synth.SetOutputToAudioStream($ms, $fmt)
        try { $synth.SpeakSsml($p[3]) } finally { $synth.SetOutputToNull() }
        $pcm = $ms.ToArray()
        # trim leading/trailing near-silence so START/END track the audible part
        $n = [int]($pcm.Length / 2); $a = 0; $b = $n - 1
        while ($a -lt $n -and [Math]::Abs([BitConverter]::ToInt16($pcm, 2 * $a)) -lt 300) { $a += 128 }
        while ($b -gt $a -and [Math]::Abs([BitConverter]::ToInt16($pcm, 2 * $b)) -lt 300) { $b -= 128 }
        $a = [Math]::Max(0, $a - 256); $b = [Math]::Min($n - 1, $b + 1024)
        $len = 2 * ($b - $a + 1)
        if ($b -le $a) { Say-Line "END`t$id"; continue }
        $rate = [int](22050 * [double]::Parse($p[2], $inv))
        $slot = 1 - $slot
        $path = Join-Path $PSScriptRoot ("tts_" + $slot + ".wav")
        $fs = [System.IO.File]::Create($path)
        $bw = New-Object System.IO.BinaryWriter($fs)
        $bw.Write($ascii.GetBytes('RIFF')); $bw.Write([int](36 + $len)); $bw.Write($ascii.GetBytes('WAVEfmt '))
        $bw.Write([int]16); $bw.Write([int16]1); $bw.Write([int16]1); $bw.Write([int]$rate); $bw.Write([int]($rate * 2))
        $bw.Write([int16]2); $bw.Write([int16]16); $bw.Write($ascii.GetBytes('data')); $bw.Write([int]$len)
        $bw.Write($pcm, 2 * $a, $len); $bw.Close()
        $player.SoundLocation = $path
        $player.Play()
        $dur = $len / 2.0 / $rate * 1000.0
        $cur = $id; $endAt = $clock.Elapsed.TotalMilliseconds + $dur
        Say-Line ("START`t" + $id + "`t" + [int]$dur)
    } catch {
        Say-Line ("ERR`t" + $id + "`t" + ($_.Exception.Message -replace '[\r\n\t]', ' '))
    }
}
$player.Stop()
"""

# ---------------------------------------------------------------- text cleaning

_EMOTICON = re.compile(
    r"(?<!\S)(?:"
    r"[:;=8xX][-'^o]?[)(\]\[DPpOo03/\\|*$@>]+"   # :D :) ;-) :P :3 xD :/ :O
    r"|[)(\]\[DPp][-']?[:;=]"                     # D: (:
    r"|\\o/|\\o|o/|\\0/"                          # waves
    r"|\^[_.\-]?\^|[-=>]_+[-=<]|T_T|;_;|u_u|O_O|o_o|0_0|>\.<|-\.-"
    r")(?=\s|$|[.,!?])")
_LETTER_TOKEN = re.compile(r"[^\W_]", re.UNICODE)


def _keep_char(ch):
    if ch.isalnum() or ch in " .,!?'-:;" or ch == _PAUSE:
        return True
    return ch in "’‘"


def clean_text(text):
    """Turn a speech-bubble string into plain speakable text ('' = say nothing).
    Ellipsis pauses come back as _PAUSE characters (see to_ssml)."""
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"[\r\n\t\f\v]+", " ", s)
    s = s.replace("…", "...")
    s = re.sub(r"^\s*(?:>+|\$|#|PS [^>]*>)\s+", "", s)          # terminal prompt "> cmd"
    s = re.sub(r"</3", " heartbreak ", s)
    s = re.sub(r"(?<![\w<])<3+(?!\d)", " love ", s)
    s = _EMOTICON.sub(" ", s)
    s = re.sub(r"\*+([^*]*?)\*+", r" \1 ", s)                     # *yawn* -> yawn
    s = re.sub(r"(\d)\s*%", r"\1 percent", s)
    s = re.sub(r"(?<=\w)\s*&\s*(?=\w)", " and ", s)
    s = re.sub(r"\.{2,}|\s*-{2,}\s*|—", f" {_PAUSE} ", s)  # ... / -- / em-dash -> pause
    out = []
    for tok in s.split():
        if tok == _PAUSE:
            out.append(tok)
            continue
        if not _LETTER_TOKEN.search(tok):                           # grawlix, ♪, ✻, !!!, emoji
            continue
        tok = "".join(ch for ch in tok if _keep_char(ch) and unicodedata.category(ch)[0] != "S")
        tok = re.sub(r"([!?.,])\1+", r"\1", tok)                     # !!! -> !
        tok = tok.lstrip("-:;'’‘").rstrip("-:;'’‘")
        if tok:
            out.append(tok)
    # collapse pause runs and drop pauses at the edges
    words = []
    for tok in out:
        if tok == _PAUSE and (not words or words[-1] == _PAUSE):
            continue
        words.append(tok)
    while words and words[-1] == _PAUSE:
        words.pop()
    s = " ".join(words)
    if sum(ch.isalpha() for ch in s) < 2:
        return ""
    if len(s) > MAX_CHARS:
        cut = s.rfind(" ", 0, MAX_CHARS)
        s = s[:cut if cut > MAX_CHARS // 2 else MAX_CHARS].rstrip(" ,;:-" + _PAUSE)
    return s


def to_ssml(clean, voice_name, v):
    body = html.escape(clean, quote=True).replace(_PAUSE, '<break time="350ms"/>')
    prosody = (f'<prosody pitch="{v["pitch"]}" rate="{v["rate"]}" range="{v["range"]}" '
               f'volume="{v["volume"]}">{body}</prosody>')
    if voice_name:
        prosody = f'<voice name="{html.escape(voice_name, quote=True)}">{prosody}</voice>'
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">'
            + prosody + '</speak>')


# ---------------------------------------------------------------- speaker

class Speaker:
    """Non-blocking TTS for the pets. say()/stop() only enqueue; a worker thread owns the helper."""

    def __init__(self, work_dir: str):
        self.work_dir = work_dir
        self.failed = None            # str once the helper can't be used
        self.engine_voices = []       # [(name, gender)] reported by the helper
        self.log = []                 # recent non-START/END helper lines, for diagnostics
        self._lock = threading.Lock()
        self._q = queue.Queue()
        self._ready = threading.Event()
        self._proc = None
        self._worker = None
        self._closed = False
        self._seq = 0
        self._want = 0                # id of the newest request; older audio is stale
        self._playing = None          # id the helper says is playing
        self._deadline = 0.0          # safety net in case END goes missing
        self._starts = 0
        self._last_start = 0.0

    # ---- public API
    def say(self, text: str, who: str = "clawd") -> None:
        try:
            if self._closed:
                return
            clean = clean_text(text)
            with self._lock:
                self._seq += 1
                self._want = self._seq
                self._playing = None
                rid = self._seq
            if not clean:
                self._q.put(("STOP",))
                return
            self._q.put(("SAY", rid, who if who in VOICES else "clawd", clean))
            self._ensure_worker()
        except Exception:
            pass

    def stop(self) -> None:
        try:
            with self._lock:
                self._seq += 1
                self._want = self._seq
                self._playing = None
            if self._worker is not None:
                self._q.put(("STOP",))
        except Exception:
            pass

    @property
    def speaking(self) -> bool:
        p = self._playing
        return p is not None and p == self._want and time.monotonic() < self._deadline

    def close(self) -> None:
        self._closed = True
        self._playing = None
        self._q.put(("QUIT",))
        proc = self._proc
        if proc and proc.poll() is None:
            try:
                proc.stdin.write("QUIT\n")
                proc.stdin.flush()
                proc.wait(0.5)
            except Exception:
                pass
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass

    # ---- internals
    def _ensure_worker(self):
        if self._worker is None:
            self._worker = threading.Thread(target=self._run, name="tts-worker", daemon=True)
            self._worker.start()

    def _start_helper(self):
        """(Re)start the PowerShell helper. Runs on the worker thread."""
        if self._starts >= 3 or time.monotonic() - self._last_start < 5.0 and self._starts:
            return False
        self._starts += 1
        self._last_start = time.monotonic()
        self._ready.clear()
        try:
            os.makedirs(self.work_dir, exist_ok=True)
            path = os.path.join(self.work_dir, "tts_helper.ps1")
            with open(path, "w", encoding="utf-8") as f:
                f.write(_SCRIPT)
            proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", path],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception as e:
            self.failed = f"couldn't start the TTS helper: {e}"
            return False
        self._proc = proc
        threading.Thread(target=self._reader, args=(proc,), name="tts-reader", daemon=True).start()
        return True

    def _alive(self):
        return self._proc is not None and self._proc.poll() is None

    def _send(self, line):
        try:
            self._proc.stdin.write(line + "\n")
            self._proc.stdin.flush()
            return True
        except Exception:
            return False

    def _pick_voice(self, v):
        names = self.engine_voices
        for want in v["prefer"]:
            for name, _ in names:
                if want.lower() in name.lower():
                    return name
        for name, gender in names:
            if gender.lower() == v["gender"].lower():
                return name
        return names[0][0] if names else None

    def _run(self):
        while True:
            items = [self._q.get()]
            try:                                   # coalesce: only the newest queued request matters
                while True:
                    items.append(self._q.get_nowait())
            except queue.Empty:
                pass
            if self._closed or any(it[0] == "QUIT" for it in items):
                return
            item = items[-1]
            if item[0] == "STOP":
                if self._alive():
                    self._send("STOP")
                continue
            _, rid, who, clean = item
            if not self._alive() and not self._start_helper():
                continue
            t_end = time.monotonic() + 15.0
            while not self._ready.wait(0.1) and self._alive() and time.monotonic() < t_end:
                pass
            if not self._ready.is_set() or not self._alive():
                continue
            if rid != self._want or self._closed:            # superseded while the helper started
                continue
            v = VOICES[who]
            ssml = to_ssml(clean, self._pick_voice(v), v)
            self._send(f"SAY\t{rid}\t{v['factor']}\t{ssml}")

    def _reader(self, proc):
        try:
            for raw in proc.stdout:
                parts = raw.rstrip("\r\n").split("\t")
                tag = parts[0]
                if tag not in ("START", "END"):
                    self.log = (self.log + [raw.strip()])[-20:]
                if tag == "READY":
                    vs = []
                    for item in (parts[1].split("|") if len(parts) > 1 and parts[1] else []):
                        name, _, gender = item.rpartition(":")
                        vs.append((name or gender, gender if name else ""))
                    self.engine_voices = vs
                    self.failed = None
                    self._ready.set()
                elif tag == "START" and len(parts) >= 3:
                    try:
                        rid, ms = int(parts[1]), int(parts[2])
                    except ValueError:
                        continue
                    with self._lock:
                        if rid == self._want:
                            self._playing = rid
                            self._deadline = time.monotonic() + ms / 1000.0 + 0.75
                elif tag == "END" and len(parts) >= 2:
                    try:
                        rid = int(parts[1])
                    except ValueError:
                        continue
                    with self._lock:
                        if self._playing == rid:
                            self._playing = None
                elif tag == "ERR" and len(parts) >= 2 and parts[1] == "-":
                    self.failed = parts[2] if len(parts) > 2 else "TTS helper failed"
        except Exception:
            pass
        if proc is self._proc:
            self._playing = None
            self._ready.clear()
            if not self._closed:
                self.failed = self.failed or "TTS helper exited"
