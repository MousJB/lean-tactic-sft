"""LoRA fine-tune of a small causal LM on (state -> tactic) pairs.

    python -m tacticsft.train --out runs/qwen05 --train-examples 20000
"""
from __future__ import annotations

import argparse
import csv
import random
import time
from pathlib import Path

import torch

from .data import collate, encode_example, load_split

DEFAULT_TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def add_lora(model, r: int, alpha: int, dropout: float, targets: list[str]):
    from peft import LoraConfig, get_peft_model

    cfg = LoraConfig(r=r, lora_alpha=alpha, lora_dropout=dropout, target_modules=targets, task_type="CAUSAL_LM")
    return get_peft_model(model, cfg)


def train_loop(model, examples, pad_id, device, epochs, batch_size, grad_accum, lr, log_path=None, amp=True, seed=0, max_steps=None):
    """Plain loop: fp16 autocast, GradScaler, gradient accumulation, linear decay. Returns the loss history."""
    rng = random.Random(seed)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
    use_amp = amp and device.startswith("cuda")
    scaler = torch.cuda.amp.GradScaler() if use_amp else None
    steps_per_epoch = max(1, len(examples) // (batch_size * grad_accum))
    total = steps_per_epoch * epochs if max_steps is None else max_steps
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: max(0.0, 1 - s / max(1, total)) * min(1.0, (s + 1) / 20))
    model.train()
    history, step, t0 = [], 0, time.time()
    writer = None
    if log_path:
        f = open(log_path, "w", newline="")
        writer = csv.writer(f)
        writer.writerow(["step", "loss", "lr"])
    for _ in range(epochs):
        order = list(range(len(examples)))
        rng.shuffle(order)
        for s in range(steps_per_epoch):
            opt.zero_grad(set_to_none=True)
            running = 0.0
            for a in range(grad_accum):
                lo = (s * grad_accum + a) * batch_size
                batch = collate([examples[i] for i in order[lo : lo + batch_size]], pad_id)
                batch = {k: v.to(device) for k, v in batch.items()}
                with torch.autocast("cuda", dtype=torch.float16, enabled=use_amp):
                    loss = model(**batch).loss / grad_accum
                (scaler.scale(loss) if scaler else loss).backward()
                running += loss.item()
            if scaler:
                scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            if scaler:
                scaler.step(opt)
                scaler.update()
            else:
                opt.step()
            sched.step()
            step += 1
            history.append(running)
            if writer:
                writer.writerow([step, f"{running:.4f}", f"{sched.get_last_lr()[0]:.2e}"])
            if step % 20 == 0:
                print(f"step {step}/{total} loss {running:.3f} ({time.time() - t0:.0f}s)", flush=True)
            if step >= total:
                break
        if step >= total:
            break
    if writer:
        f.close()
    return history


def main() -> None:
    from transformers import AutoModelForCausalLM, AutoTokenizer

    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-0.5B")
    ap.add_argument("--out", required=True)
    ap.add_argument("--train-examples", type=int, default=20000)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--max-len", type=int, default=768)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.base)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    raw = load_split("train", args.train_examples)
    examples = [e for e in (encode_example(tok, r["state"], r["tactic"], args.max_len) for r in raw) if e]
    print(f"{len(examples)} training examples (of {len(raw)}; the rest were too long)")

    model = AutoModelForCausalLM.from_pretrained(args.base, torch_dtype=torch.float32).to(args.device)
    model.gradient_checkpointing_enable()
    model.enable_input_require_grads()
    model = add_lora(model, args.rank, 2 * args.rank, 0.05, DEFAULT_TARGETS)
    model.print_trainable_parameters()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    train_loop(model, examples, tok.pad_token_id, args.device, args.epochs, args.batch_size, args.grad_accum, args.lr, out / "loss.csv")
    model.save_pretrained(out / "adapter")
    tok.save_pretrained(out / "adapter")


if __name__ == "__main__":
    main()
