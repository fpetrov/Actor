"""Rephrase public, untargeted templates selected by actions in completed rooms."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import random
import sys
import time

from actor_research import artifacts as files, phrasing, qwen
from actor_vigil import dialogue, requests
from actor_vigil.actions import printable
from actor_vigil.dialogue import SAYINGS, Statement, phrase

STARTS = list(range(702, 714, 2))
SPEC = "vigil.reword.v1"
SHUFFLE = 7119
STYLES = {
    "ru": "Передай смысл реплики другими словами в разговорной речи. Используй только русский язык.",
    "en": "Express the same idea in different words. Use only conversational English.",
}
GUIDE = ("Rewrite one short line from a village game. Keep who is asking and who needs help. "
         "No role labels, explanations, answers, names or quotes. Maximum 70 characters.")


def sample(root):
    panel = files.read_json(root / "panel.json")["panel"]
    if panel["seeds"][::2] != STARTS or len(panel["arms"]) != 9:
        raise ValueError("Expected the six even channel blocks")
    histogram, hashes = Counter(), {}
    for seed in STARTS:
        for arm in panel["arms"]:
            folder = root / f"{seed}-{arm}"
            manifest = files.verify(folder)
            name = f"match-{seed}.json"
            if name not in manifest["files_sha256"]:
                raise ValueError("Missing native match results")
            row = files.read_json(folder / name)
            if row["seed"] != seed or row["winner"] not in ("village", "monster"):
                raise ValueError("Require completed matches")
            histogram.update(row["intents"])
            hashes[folder.name] = files.checksum(folder / "manifest.json")
    return dict(accepted=dict(histogram), matches=hashes)


def prompts(histogram):
    # Counts alone choose the templates. The local model gets no log, key,
    # role, map, roster, seed or actual participant utterance.
    cases = []
    for act in sorted(histogram):
        if any("{who}" in form for form in SAYINGS[act]):
            continue
        for i in range(len(SAYINGS[act])):
            text = phrase(Statement(act), {}, i)
            for lang, hint in STYLES.items():
                cases.append((act, i, lang, [{"role": "system", "content": GUIDE},
                              {"role": "user", "content": hint + "\n" + text}]))
    random.Random(SHUFFLE).shuffle(cases)
    return cases


def decode(reply, stopped):
    if not stopped or "<think" in reply or "</think" in reply or "\n" in reply.strip():
        return ""
    clean = reply.strip().strip('"«»“”').strip().replace("’", "'")
    return clean if len(clean) <= 80 and printable(clean) else ""


def phrases(model, device, cases):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    qwen.verify(model)
    if device == "mps" and not torch.backends.mps.is_available():
        raise ValueError("Metal unavailable")
    if not 0 < len(cases) <= 128:
        raise ValueError("Expected 1–128 public requests")
    tok = AutoTokenizer.from_pretrained(model, local_files_only=True, trust_remote_code=False)
    net = AutoModelForCausalLM.from_pretrained(model, local_files_only=True, use_safetensors=True,
        trust_remote_code=False, attn_implementation="eager",
        dtype=torch.float16 if device == "mps" else torch.float32).to(device).eval()
    result, usage = [], Counter()
    with torch.inference_mode():
        for _, _, _, messages in cases:
            text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                           enable_thinking=False)
            data = tok(text, return_tensors="pt", add_special_tokens=False).to(device)
            prefix = data.input_ids.shape[1]
            output = net.generate(**data, do_sample=False, temperature=None, top_p=None, top_k=None,
                                  max_new_tokens=48, pad_token_id=tok.eos_token_id)[0, prefix:].tolist()
            usage.update(calls=1, input=prefix, output=len(output))
            words = decode(tok.decode(output, skip_special_tokens=True), output[-1] == tok.eos_token_id)
            result.append(words)
    return result, dict(usage)


def generate(args):
    source = sample(args.root)
    cases = prompts(source["accepted"])
    cfg = dict(study=SPEC, model=qwen.REVISION, device=args.device, shuffle=SHUFFLE,
               prompt_hash=files.digest(cases), **source)
    run = files.Run(args.output, cfg)
    before = time.monotonic()
    outputs, usage = phrases(args.local, args.device, cases)
    files.save(args.output / "lines.json", outputs)
    run.finish(dict(config_sha256=run.config, usage=usage, unavailable=outputs.count("")),
               [sys.modules[__name__], dialogue, requests, qwen, files],
               timing=dict(seconds=round(time.monotonic() - before, 3)))
    files.verify(args.output)


def group(label):
    return {"summon": "request", "follow_up": "ask"}.get(label,
        label if label in requests.ACTS else "unknown")


def metrics(expected, guesses):
    if not expected or len(expected) != len(guesses):
        raise ValueError("Missing judgements")
    out = Counter()
    for y, guess in zip(expected, guesses, strict=True):
        y, guess = group(y), group(guess)
        out["n"] += 1
        out["asked"] += y != "unknown"
        out["recognised"] += y != "unknown" and y == guess
        out["missed"] += y != "unknown" and guess == "unknown"
        out["confusion"] += y != "unknown" and guess not in (y, "unknown")
        out["false"] += y == "unknown" and guess != "unknown"
        out["false_alarm"] += y != guess and guess in ("danger", "request", "alarm")
    return dict(out)


def assess(acts, words, manual):
    if len(words) != len(acts) or len(words) != len(manual) or not set(manual) <= set(phrasing.LABELS):
        raise ValueError("Incomplete annotation")
    lexicon = dialogue.vocabulary({})
    out = {}
    for name, rule in (("literal", dialogue.interpret), ("requests", requests.listen)):
        heard = [rule(line, lexicon).intent for line in words]
        out[name] = dict(original=metrics(acts, heard), review=metrics(manual, heard),
                         exact=sum(x == y for x, y in zip(heard, acts, strict=True)))
    return dict(comprehension=out, preserved=metrics(acts, manual), unchanged=sum(
        dialogue.interpret(text, lexicon).intent == act for text, act in zip(words, acts, strict=True)))


def score(args):
    manifest = files.verify(args.source)
    meta = files.read_json(args.source / "config.json")
    cases = prompts(meta["accepted"])
    if (meta["study"] != SPEC or files.digest(cases) != meta["prompt_hash"]
            or "lines.json" not in manifest["files_sha256"]):
        raise ValueError("Unexpected generation or template change")
    words = files.read_json(args.source / "lines.json")
    labels = files.read_json(args.labels)
    if (labels["lines_sha256"] != manifest["files_sha256"]["lines.json"]
            or len(cases) != len(words) or len(cases) != len(labels["review"])
            or any(text and decode(text, True) != text for text in words)):
        raise ValueError("Labels and generations disagree")
    cfg = dict(study="vigil.reword.score.v1", source=files.checksum(args.source / "manifest.json"),
               labels=files.checksum(args.labels))
    results = {}
    for lang in ("all", *STYLES):
        indices = [i for i, c in enumerate(cases) if lang == "all" or c[2] == lang]
        results[lang] = assess([cases[i][0] for i in indices], [words[i] for i in indices],
                               [labels["review"][i] for i in indices])
    run = files.Run(args.output, cfg)
    run.finish(dict(config_sha256=run.config, results=results),
               [sys.modules[__name__], dialogue, requests, phrasing, files])
    files.verify(args.output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    steps = cli.add_subparsers(required=True)
    create = steps.add_parser("generate")
    create.add_argument("--root", type=Path, required=True)
    create.add_argument("--local", type=Path, required=True)
    create.add_argument("--device", choices=("cpu", "mps"), required=True)
    create.add_argument("--output", type=Path, required=True)
    create.set_defaults(go=generate)
    read = steps.add_parser("score")
    read.add_argument("--source", type=Path, required=True)
    read.add_argument("--labels", type=Path, required=True)
    read.add_argument("--output", type=Path, required=True)
    read.set_defaults(go=score)
    args = cli.parse_args()
    args.go(args)
