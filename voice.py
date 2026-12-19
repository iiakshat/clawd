"""voice.py - offline voice commands for Clawd.

Preferred engine: Vosk (pip install vosk sounddevice) with a model in <app dir>/models/vosk-model-*.
It transcribes freely (so Clawd can show what he heard) and, on the same audio, runs a second
recognizer restricted to the COMMANDS phrases; the two are combined with fuzzy matching.

Fallback (no Vosk): one hidden PowerShell helper runs the WinRT recognizer, then the older SAPI
engine. Those only know the fixed phrases in COMMANDS, so the "transcript" is the matched phrase.

Listener(work_dir) returns whichever works. Shared interface: ready, listening, engine, failed,
partial (live words while listening), listen(), poll(), clear(), close().
"""
import difflib
import glob
import json
import os
import queue
import re
import subprocess
import threading
import time

# action -> phrases that trigger it. Your quick links (set_links) add "open <name>" -> "link:<index>".
COMMANDS = {
    "claude": ["claude", "hey claude", "open claude", "claude open", "ask claude", "claude ai", "open claude ai",
               "help me", "help", "i need help", "claude help me", "open cloud", "hey cloud", "clawed"],
    "chrome": ["chrome", "open chrome", "launch chrome", "open google chrome", "open browser", "open the browser"],
    "teams": ["teams", "open teams", "launch teams", "microsoft teams", "open microsoft teams"],
    "code": ["open code", "open vs code", "vs code", "open visual studio code", "let's code"],
    "notepad": ["open notepad", "notepad", "open note pad", "note pad"],
    "calculator": ["open calculator", "calculator"],
    "explorer": ["open files", "open file explorer", "open explorer", "my files"],
    "settings": ["open settings", "settings"],
    "youtube": ["open youtube", "youtube"],
    "gmail": ["open gmail", "gmail"],
    "outlook": ["outlook", "open outlook", "launch outlook", "open mail", "open my mail", "check mail", "check my mail",
                "open email", "check email", "email"],
    "mute": ["shut up", "shutup", "mute", "be quiet", "quiet", "silence", "mute the sound", "mute volume",
             "stop the noise", "sound off", "volume off", "turn the sound off", "turn off the sound"],
    "unmute": ["unmute", "sound on", "volume on", "unmute the sound"],
    "vol_up": ["volume up", "louder", "turn it up"],
    "vol_down": ["volume down", "quieter", "turn it down"],
    "lock": ["lock screen", "lock my pc", "lock the computer"],
    "time": ["what time is it", "what's the time", "time"],
    "dance": ["dance", "let's dance", "dance for me"],
    "sleep": ["go to sleep", "sleep", "take a nap"],
    "meditate": ["meditate"],
    "jump": ["jump", "hop"],
    "love": ["good boy", "good job", "i love you", "thank you", "thanks", "good clawd"],
    "whoami": ["who are you", "what are you", "what's your name"],
    "hello": ["hello", "hi", "hey", "hi clawd", "hello clawd"],
    "joke": ["tell me a joke", "joke"],
    "bye": ["bye", "goodbye", "go away", "bye clawd"],
    "focus": ["start focus", "focus mode", "start pomodoro", "pomodoro", "let's focus", "focus time"],
    "unfocus": ["stop focus", "end focus", "cancel focus", "stop pomodoro", "stop focus mode", "end focus mode",
                "focus mode off", "turn off focus mode", "exit focus", "exit focus mode", "stop focusing"],
    "hide": ["hide and seek", "let's play hide and seek", "play hide and seek"],
    "fetch": ["fetch", "play fetch", "let's play fetch", "get the ball", "ball"],
    "feed": ["cookie", "feed", "want a cookie", "here's a cookie", "snack time"],
    "duck": ["rubber duck", "duck", "squeaky toy", "duckie"],
    "frisbee": ["frisbee", "play frisbee", "throw the frisbee"],
    "donut": ["donut", "doughnut", "want a donut"],
    "pizza": ["pizza", "want pizza", "pizza time"],
    "coffee": ["coffee", "want coffee", "have some coffee", "coffee time"],
    "balloon": ["balloon", "pop the balloon", "pop a balloon"],
    "toys_away": ["put the toys away", "clean up", "put it away"],
    "panic": ["fire", "fire fire", "there's a fire", "run for your life"],
    "doom": ["we're doomed", "we are doomed", "it's over", "game over"],
    "angry": ["angry birds", "angry clawd", "slingshot", "play angry birds"],
    "basketball": ["basketball", "play basketball", "shoot hoops"],
}
BASE_PHRASES = {p: action for action, ps in COMMANDS.items() for p in ps}
PHRASES = dict(BASE_PHRASES)


def set_links(names):
    """Make each quick link speakable: 'open <name>', '<name>', ... -> 'link:<index>'.
    Call before creating a Listener (listeners read PHRASES when they start)."""
    global PHRASES
    out = dict(BASE_PHRASES)
    for i, name in enumerate(names):
        n = _norm(name)
        if not n:
            continue
        for p in (n, f"open {n}", f"go to {n}", f"launch {n}", f"start {n}", f"hey {n}", f"open up {n}"):
            out[p] = f"link:{i}"
    PHRASES = out


def phrases_for(action):
    return [p for p, a in PHRASES.items() if a == action]


def _norm(text):
    return " ".join(re.sub(r"[^a-z' ]+", " ", text.lower()).split())


def match(text):
    """Best action for a free transcript, or None. Exact phrase > phrase inside the sentence > fuzzy."""
    return match_info(text)[0]


def match_info(text):
    """(action, how) where how is 'exact', 'inside', 'fuzzy' or None."""
    t = _norm(text.replace("[unk]", " "))
    if not t:
        return None, None
    if t in PHRASES:
        return PHRASES[t], "exact"
    padded = f" {t} "
    inside = [p for p in PHRASES if f" {p} " in padded]
    if not inside:                                      # "you tube" -> "youtube"
        squashed = t.replace(" ", "")
        inside = [p for p in PHRASES if len(p) >= 5 and p.replace(" ", "") in squashed]
    if inside:
        return PHRASES[max(inside, key=len)], "inside"  # "please open chrome now" -> "open chrome"
    best, score = None, 0.0
    for p in PHRASES:                                   # whole utterance vs phrase ("opn crome")
        s = difflib.SequenceMatcher(None, t, p).ratio()
        if s > score:
            best, score = p, s
    words = t.split()
    for p in PHRASES:                                   # any run of words vs phrase ("uh open crome please")
        n = len(p.split())
        for i in range(len(words) - n + 1):
            s = difflib.SequenceMatcher(None, " ".join(words[i:i + n]), p).ratio() - 0.04
            if s > score:
                best, score = p, s
    return (PHRASES[best], "fuzzy") if best and score >= 0.8 else (None, None)


def find_vosk_model(work_dir):
    hits = sorted(glob.glob(os.path.join(work_dir, "models", "vosk-model*")))
    return next((h for h in hits if os.path.isdir(h)), None)


class VoskListener:
    """Free transcription + command grammar on the same mic audio, all offline.
    poll() yields ('ok', action_or_None, transcript, confidence), ('none', reason) or ('err', msg)."""

    RATE = 16000
    NO_SPEECH = 6.0      # give up if nothing was said for this long
    MAX_TALK = 7.0       # cut off an utterance after this long

    def __init__(self, work_dir, model_dir):
        import vosk            # noqa: F401  (fail fast if missing, so Listener() can fall back)
        import sounddevice     # noqa: F401
        self.q = queue.Queue()
        self.cmd = queue.Queue()
        self.ready = self.listening = False
        self.engine = "vosk"
        self.failed = None
        self.partial = ""
        self.log = []
        self.model_dir = model_dir
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            import vosk
            vosk.SetLogLevel(-1)
            self.model = vosk.Model(self.model_dir)
            # grammar = command phrases made only of words the model knows, plus a catch-all
            ok = [p for p in PHRASES if all(self.model.vosk_model_find_word(w) >= 0 for w in p.split())]
            self.grammar = json.dumps(sorted(ok) + ["[unk]"])
            self.ready = True
        except Exception as e:
            self.failed = f"vosk model failed: {e}"
            self.q.put(("err", self.failed))
            return
        while True:
            c = self.cmd.get()
            if c == "QUIT":
                return
            try:
                self.q.put(self._listen_once())
            except Exception as e:
                self.q.put(("err", f"mic: {e}"))
            finally:
                self.listening = False

    def _listen_once(self):
        import sounddevice as sd
        import vosk
        free = vosk.KaldiRecognizer(self.model, self.RATE)
        gram = vosk.KaldiRecognizer(self.model, self.RATE, self.grammar)
        free.SetWords(True)
        gram.SetWords(True)
        self.partial = ""
        t0 = time.perf_counter()
        talk_start = None
        with sd.RawInputStream(samplerate=self.RATE, blocksize=1600, dtype="int16", channels=1) as stream:
            self.listening = True
            while True:
                if not self.cmd.empty() and self.cmd.queue[0] == "QUIT":
                    break
                data, _ = stream.read(1600)
                data = bytes(data)
                gram.AcceptWaveform(data)
                if free.AcceptWaveform(data):
                    if talk_start is not None:
                        break                                  # end of utterance (silence after speech)
                else:
                    self.partial = json.loads(free.PartialResult()).get("partial", "")
                    if self.partial and talk_start is None:
                        talk_start = time.perf_counter()
                now = time.perf_counter()
                if talk_start is None and now - t0 > self.NO_SPEECH:
                    break
                if talk_start is not None and now - talk_start > self.MAX_TALK:
                    break
        self.listening = False
        fr = json.loads(free.FinalResult())
        gr = json.loads(gram.FinalResult())
        text = fr.get("text", "").strip()
        gtext = gr.get("text", "").strip()
        gwords = gr.get("result", [])
        gconf = sum(w.get("conf", 0) for w in gwords) / len(gwords) if gwords else 0.0
        self.log = (self.log + [("vosk", f"free={text!r} gram={gtext!r} conf={gconf:.2f}")])[-20:]
        self.partial = text
        if not text and (not gtext or gtext == "[unk]"):
            return ("none", "no speech heard")
        action, how = match_info(text)
        g_action, g_how = match_info(gtext)
        if g_how == "inside" and not any(len(p.split()) > 1 and f" {p} " in f" {_norm(gtext)} "
                                         for p in phrases_for(g_action)):
            g_action = None                 # "open the ball": a lone word picked out of a sentence isn't a command
        if action and how != "fuzzy":
            conf = 0.95                     # the free transcript literally contains a command
        elif g_action and g_how in ("exact", "inside") and gconf >= 0.6:
            action, conf = g_action, gconf  # free text garbled ("deaths"), command grammar is sure ("dance")
        elif action:
            conf = 0.7
        else:
            conf = 0.0
        return ("ok", action, text or _norm(gtext.replace("[unk]", " ")), conf)

    def listen(self):
        if self.failed:
            self.q.put(("err", self.failed))
            return
        self.cmd.put("LISTEN")

    def poll(self):
        try:
            return self.q.get_nowait()
        except queue.Empty:
            return None

    def clear(self):
        while self.poll():
            pass

    def close(self):
        self.cmd.put("QUIT")


def Listener(work_dir):
    """Vosk if it's installed and a model is present, else the Windows recognizers."""
    model = find_vosk_model(work_dir)
    if model:
        try:
            return VoskListener(work_dir, model)
        except Exception:
            pass
    return WinListener(work_dir)

# Modern recognizer. Prints READY once compiled, then per LISTEN line: LISTENING, then OK/NONE/ERR.
_SCRIPT_WINRT = r"""
$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
    [Windows.Media.SpeechRecognition.SpeechRecognizer, Windows.Media.SpeechRecognition, ContentType = WindowsRuntime] | Out-Null
    $list = [System.Collections.Generic.List[string]]::new()
    foreach ($p in ([Console]::In.ReadLine() -split '\|')) { $list.Add($p) }
    $rec = New-Object Windows.Media.SpeechRecognition.SpeechRecognizer
    $c = New-Object Windows.Media.SpeechRecognition.SpeechRecognitionListConstraint -ArgumentList (,[System.Collections.Generic.IEnumerable[string]]$list)
    # PowerShell 5.1 can't call Add on a WinRT vector directly
    [System.Collections.Generic.ICollection[Windows.Media.SpeechRecognition.ISpeechRecognitionConstraint]].GetMethod('Add').Invoke($rec.Constraints, @($c.psobject.BaseObject))
    $comp = Await ($rec.CompileConstraintsAsync()) ([Windows.Media.SpeechRecognition.SpeechRecognitionCompilationResult])
    if ("$($comp.Status)" -ne 'Success') { throw "grammar compile: $($comp.Status)" }
    $rec.Timeouts.InitialSilenceTimeout = [TimeSpan]::FromSeconds(6)
    $rec.Timeouts.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(700)
    $rec.Timeouts.BabbleTimeout = [TimeSpan]::FromSeconds(5)
} catch {
    [Console]::Out.WriteLine("ERR`t" + $_.Exception.Message); [Console]::Out.Flush(); exit 1
}
$score = @{ 'High' = '0.9'; 'Medium' = '0.7'; 'Low' = '0.5' }
[Console]::Out.WriteLine("READY`twinrt"); [Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($line -eq $null -or $line -eq 'QUIT') { break }
    [Console]::Out.WriteLine("LISTENING"); [Console]::Out.Flush()
    try {
        $r = Await ($rec.RecognizeAsync()) ([Windows.Media.SpeechRecognition.SpeechRecognitionResult])
        $conf = "$($r.Confidence)"
        if ("$($r.Status)" -eq 'Success' -and $r.Text -and $score.ContainsKey($conf)) {
            [Console]::Out.WriteLine("OK`t" + $r.Text + "`t" + $score[$conf])
        } else {
            [Console]::Out.WriteLine("NONE`t" + $r.Status + " " + $conf)
        }
    } catch {
        [Console]::Out.WriteLine("ERR`t" + $_.Exception.Message)
    }
    [Console]::Out.Flush()
}
"""

# Fallback: classic SAPI engine (less accurate).
_SCRIPT_SAPI = r"""
$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Speech
    $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine
    $phrases = [Console]::In.ReadLine() -split '\|'
    $choices = New-Object System.Speech.Recognition.Choices
    $choices.Add([string[]]$phrases)
    $gb = New-Object System.Speech.Recognition.GrammarBuilder($choices)
    $gb.Culture = $rec.RecognizerInfo.Culture
    $rec.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
    $rec.SetInputToDefaultAudioDevice()
    $rec.InitialSilenceTimeout = [TimeSpan]::FromSeconds(5)
    $rec.BabbleTimeout = [TimeSpan]::FromSeconds(4)
    $rec.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(500)
} catch {
    [Console]::Out.WriteLine("ERR`t" + $_.Exception.Message); [Console]::Out.Flush(); exit 1
}
[Console]::Out.WriteLine("READY`tsapi"); [Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($line -eq $null -or $line -eq 'QUIT') { break }
    [Console]::Out.WriteLine("LISTENING"); [Console]::Out.Flush()
    try {
        $r = $rec.Recognize([TimeSpan]::FromSeconds(7))
        if ($r -ne $null) { [Console]::Out.WriteLine("OK`t" + $r.Text + "`t" + $r.Confidence) }
        else { [Console]::Out.WriteLine("NONE") }
    } catch {
        [Console]::Out.WriteLine("ERR`t" + $_.Exception.Message)
    }
    [Console]::Out.Flush()
}
"""


class WinListener:
    """Speech helper wrapper. listen() starts one recognition; poll() later yields
    ('ok', action, text, confidence), ('none', reason) or ('err', msg).
    `ready` = helper can listen, `listening` = mic is open right now, `engine` = 'winrt' | 'sapi'."""

    def __init__(self, work_dir):
        self.q = queue.Queue()
        self.work_dir = work_dir
        self.ready = self.listening = False
        self.engine = None
        self.failed = None
        self.partial = ""
        self.log = []                      # (engine, line) of every non-READY reply, for diagnostics
        self._pending = False
        self._lock = threading.Lock()
        self.proc = None
        self._start("winrt", _SCRIPT_WINRT)

    def _start(self, engine, script):
        try:
            os.makedirs(self.work_dir, exist_ok=True)
            path = os.path.join(self.work_dir, f"listener_{engine}.ps1")
            with open(path, "w", encoding="utf-8") as f:
                f.write(script)
            self.proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", path],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", bufsize=1, creationflags=subprocess.CREATE_NO_WINDOW)
            self.proc.stdin.write("|".join(PHRASES) + "\n")
            self.proc.stdin.flush()
            threading.Thread(target=self._reader, args=(engine, self.proc), daemon=True).start()
        except Exception as e:
            self.failed = f"couldn't start the speech helper: {e}"

    def _send(self, line):
        try:
            self.proc.stdin.write(line + "\n")
            self.proc.stdin.flush()
        except Exception as e:
            self.failed = f"speech helper went away: {e}"
            self.q.put(("err", self.failed))

    def _reader(self, engine, proc):
        got_ready = False
        for raw in proc.stdout:
            parts = raw.rstrip("\r\n").split("\t")
            if parts[0] != "READY":
                self.log = (self.log + [(engine, raw.strip())])[-20:]
            if parts[0] == "READY":
                got_ready = True
                with self._lock:
                    self.engine, self.ready = engine, True
                    if self._pending:
                        self._pending = False
                        self._send("LISTEN")
            elif parts[0] == "LISTENING":
                self.listening = True
            elif parts[0] == "OK" and len(parts) >= 3:
                self.listening = False
                text = parts[1].strip().lower()
                try:
                    conf = float(parts[2].replace(",", "."))
                except ValueError:
                    conf = 0.0
                self.q.put(("ok", PHRASES.get(text), text, conf))
            elif parts[0] == "NONE":
                self.listening = False
                self.q.put(("none", parts[1] if len(parts) > 1 else ""))
            elif parts[0] == "ERR":
                self.listening = False
                if not got_ready and engine == "winrt":   # modern engine unavailable: fall back to SAPI
                    self._start("sapi", _SCRIPT_SAPI)
                    return
                self.q.put(("err", parts[1] if len(parts) > 1 else "unknown error"))
        if proc is self.proc:
            self.failed = self.failed or "speech helper exited"
            self.ready = self.listening = False
            self.q.put(("err", self.failed))

    def listen(self):
        if self.failed:
            self.q.put(("err", self.failed))
            return
        with self._lock:
            if self.ready:
                self._send("LISTEN")
            else:
                self._pending = True

    def poll(self):
        try:
            return self.q.get_nowait()
        except queue.Empty:
            return None

    def clear(self):
        while self.poll():
            pass

    def close(self):
        if self.proc and self.proc.poll() is None:
            try:
                self._send("QUIT")
                self.proc.wait(1.0)
            except Exception:
                self.proc.kill()
