"""Wake-word detection using a tiny offline Vosk model limited to a few phrases.

Vosk is only fed audio when the room isn't silent (energy gate), so CPU use
stays near zero while nobody is talking.

False wakes: a grammar with only the wake word makes Vosk force anything that
sounds a bit like it ("orchard", "Rick", "picture") onto the wake word. So the
grammar also holds a few hundred everyday "decoy" words for near-misses to land
on, and the wake word only counts at the start or end of what you said, not
when you mention it mid-sentence.
"""
import json
import time
from collections import deque
from dataclasses import dataclass

from vosk import KaldiRecognizer

from .audio import RATE, Mic

PREFIXES = ("hey", "ok", "okay", "yo")

# Everyday words, plus sounds that are easy to confuse with names. Words missing
# from the model's vocabulary are dropped automatically.
DECOYS = """the be to of and a in that have i it for not on with he as you do at this but his by from they we say her
she or an will my one all would there their what so up out if about who get which go me when make can like time no just
him know take people into year your good some could them see other than then now look only come its over think also back
after use two how our work first well way even new want because any these give day most us is was are been has had were
said did getting going made right left top down hand hard part place case week point home water room mother area money
story fact month lot study book eye job word business issue side kind head house service friend father power hour game
line end member law car city name team minute idea kid body information face others level office door health person art
war history party result change morning reason research girl guy moment air teacher force education foot boy age policy
music market sense nation plan college interest death experience effect class control care field development role effort
rate heart drug show leader light voice wife police mind price report decision son view relationship town road arm
difference value building action model season society tax director position player record paper space ground form event
official matter center couple site project activity star table need court produce eat sit stand lose pay meet include
continue set learn lead understand watch follow stop create speak read allow add spend grow open walk win offer remember
love consider appear buy wait serve die send expect build stay fall cut reach kill remain suggest raise pass sell require
decide pull rich red card yard guard chart charge bird third heard church chair cheer chip rip ridge bridge bread bed
shed pitch picture witch switch itch catch match march orchard order border reward regard retired richer richest ricky
rick riches ritual british critical political wretched richie ricardo retch wrench french fridge
yeah hello hi bro dude please thanks sorry wow cool nice really very much more next play pause""".split()


@dataclass
class WakeHit:
    # If you said "Richard, what time is it" in one breath, this holds that
    # whole utterance so we don't make you repeat the command.
    inline_audio: bytes | None


def _in_vocab(model, word: str) -> bool:
    try:
        import vosk
        return vosk._c.vosk_model_find_word(model._handle, word.encode()) >= 0
    except Exception:  # noqa: BLE001 - unknown model build: just skip the decoy
        return False


class WakeListener:
    def __init__(self, model, cfg, audio_cfg, mic: Mic):
        self.word = cfg.get("word", "richard").lower()
        self.min_conf = cfg.get("min_confidence", 0.75)
        self.gate = audio_cfg.get("energy_gate", True)
        self.mic = mic
        phrases = [self.word] + [f"{p} {self.word}" for p in PREFIXES]
        taken = {self.word, *PREFIXES}
        decoys = sorted({w for w in DECOYS if w not in taken and _in_vocab(model, w)})
        self.rec = KaldiRecognizer(model, RATE, json.dumps(phrases + decoys + ["[unk]"]))
        self.rec.SetWords(True)

    def _check(self, result: dict, utt: bytes) -> WakeHit | None:
        words = result.get("result", [])
        for i, w in enumerate(words):
            if w.get("word") != self.word or w.get("conf", 0) < self.min_conf:
                continue
            # only "Richard ...", "hey Richard ...", or "..., Richard" - not a mention mid-sentence
            before = [x for x in words[:i]
                      if not (x.get("word") == "[unk]" and x.get("end", 0) - x.get("start", 0) < 0.35)]
            at_start = all(x.get("word") in PREFIXES for x in before)
            at_end = i == len(words) - 1
            if not (at_start or at_end):
                continue
            trailing = len(words) - i - 1
            return WakeHit(inline_audio=utt if at_start and trailing >= 2 else None)
        return None

    def wait(self) -> WakeHit:
        self.rec.Reset()
        self.mic.flush()
        preroll: deque[bytes] = deque(maxlen=4)
        utt = bytearray()
        open_until = 0.0
        max_utt = RATE * 2 * 20

        while True:
            chunk = self.mic.read()
            loud = self.mic.level(chunk) > self.mic.threshold
            now = time.monotonic()
            if loud:
                open_until = now + 1.2

            if self.gate and now > open_until:
                if utt:                         # sound just ended: finish the utterance
                    hit = self._check(json.loads(self.rec.FinalResult()), bytes(utt))
                    utt.clear()
                    if hit:
                        return hit
                preroll.append(chunk)
                continue

            data = b"".join(preroll) + chunk
            preroll.clear()
            utt += data
            if self.rec.AcceptWaveform(data):
                hit = self._check(json.loads(self.rec.Result()), bytes(utt))
                utt.clear()
                if hit:
                    return hit
            if len(utt) > max_utt:
                del utt[: len(utt) - max_utt // 2]
