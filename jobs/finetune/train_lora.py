"""QLoRA fine-tuning pipeline (M10t) for Qwen2.5-1.5B-Instruct or Llama-3.2-1B-Instruct.

Designed to run on a single Colab/Kaggle T4 GPU (16 GB VRAM) with 4-bit NF4 QLoRA,
records all hyperparameters and training stats, merges the adapter into FP16 weights,
and prepares an Ollama Modelfile + GGUF conversion command for release upload.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TrainingSettings:
    base_model: str = "Qwen/Qwen2.5-1.5B-Instruct"
    train_file: str = "jobs/finetune/data/train.jsonl"
    val_file: str = "jobs/finetune/data/val.jsonl"
    output_dir: str = "jobs/finetune/outputs/lora-adapter"
    merged_dir: str = "jobs/finetune/outputs/merged-fp16"
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    learning_rate: float = 2e-4
    num_train_epochs: int = 3
    per_device_train_batch_size: int = 4
    gradient_accumulation_steps: int = 4
    max_seq_length: int = 1536
    warmup_ratio: float = 0.05
    weight_decay: float = 0.01
    seed: int = 42
    quantization: str = "nf4-4bit"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def render_modelfile(gguf_filename: str = "idea-scorer-1.5b-q4_k_m.gguf") -> str:
    return (
        f"FROM ./{gguf_filename}\n"
        'PARAMETER temperature 0.1\n'
        'PARAMETER num_ctx 2048\n'
        'SYSTEM "You score startup/student ideas strictly against the provided rubric and JSON schema, citing only provided evidence IDs."\n'
    )


def run_training(settings: TrainingSettings) -> dict[str, Any]:
    """Execute QLoRA training with PEFT + TRL on CUDA GPU and merge adapter."""
    try:
        import torch  # type: ignore[import-not-found]
        from datasets import Dataset  # type: ignore[import-not-found]
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training  # type: ignore[import-not-found]
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig  # type: ignore[import-not-found]
        from trl import SFTConfig, SFTTrainer  # type: ignore[import-not-found]
    except ImportError as exc:
        msg = (
            "GPU training dependencies are missing in this environment. "
            "Run on Colab/Kaggle GPU or install: "
            "pip install torch transformers datasets peft trl bitsandbytes accelerate"
        )
        raise RuntimeError(msg) from exc

    train_rows = load_jsonl(Path(settings.train_file))
    val_rows = load_jsonl(Path(settings.val_file))

    tokenizer = AutoTokenizer.from_pretrained(settings.base_model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    def _to_text(row: dict[str, Any]) -> dict[str, str]:
        return {
            "text": tokenizer.apply_chat_template(
                row["messages"],
                tokenize=False,
                add_generation_prompt=False,
            )
        }

    train_ds = Dataset.from_list([_to_text(r) for r in train_rows])
    val_ds = Dataset.from_list([_to_text(r) for r in val_rows])

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
        bnb_4bit_use_double_quant=True,
    )
    model = AutoModelForCausalLM.from_pretrained(
        settings.base_model,
        quantization_config=bnb_config,
        device_map="auto",
        trust_remote_code=True,
    )
    model = prepare_model_for_kbit_training(model)

    lora_cfg = LoraConfig(
        r=settings.lora_r,
        lora_alpha=settings.lora_alpha,
        lora_dropout=settings.lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(model, lora_cfg)

    sft_args = SFTConfig(
        output_dir=settings.output_dir,
        num_train_epochs=settings.num_train_epochs,
        per_device_train_batch_size=settings.per_device_train_batch_size,
        gradient_accumulation_steps=settings.gradient_accumulation_steps,
        learning_rate=settings.learning_rate,
        warmup_ratio=settings.warmup_ratio,
        weight_decay=settings.weight_decay,
        logging_steps=10,
        eval_strategy="epoch",
        save_strategy="epoch",
        fp16=True,
        seed=settings.seed,
        max_length=settings.max_seq_length,
        dataset_text_field="text",
        report_to="none",
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        processing_class=tokenizer,
    )
    train_result = trainer.train()
    eval_metrics = trainer.evaluate()

    adapter_dir = Path(settings.output_dir)
    adapter_dir.mkdir(parents=True, exist_ok=True)
    trainer.save_model(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))

    # Merge LoRA adapter into clean FP16 model for GGUF / Ollama export
    from peft import AutoPeftModelForCausalLM  # type: ignore[import-not-found]

    merged_dir = Path(settings.merged_dir)
    merged_dir.mkdir(parents=True, exist_ok=True)
    peft_model = AutoPeftModelForCausalLM.from_pretrained(
        str(adapter_dir),
        torch_dtype=torch.float16,
        device_map="cpu",
    )
    merged_model = peft_model.merge_and_unload()
    merged_model.save_pretrained(str(merged_dir), safe_serialization=True)
    tokenizer.save_pretrained(str(merged_dir))
    (merged_dir / "Modelfile").write_text(render_modelfile(), encoding="utf-8")

    summary = {
        "completed_at": datetime.now(UTC).isoformat(),
        "settings": asdict(settings),
        "train_examples": len(train_rows),
        "val_examples": len(val_rows),
        "train_loss": float(train_result.training_loss),
        "eval_metrics": {k: float(v) for k, v in eval_metrics.items() if isinstance(v, (int, float))},
        "merged_dir": str(merged_dir),
    }
    meta_path = Path(settings.output_dir).parent / "run_settings.json"
    meta_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="QLoRA fine-tuning for M10 scoring model")
    parser.add_argument("--base-model", default=TrainingSettings.base_model)
    parser.add_argument("--train-file", default=TrainingSettings.train_file)
    parser.add_argument("--val-file", default=TrainingSettings.val_file)
    parser.add_argument("--output-dir", default=TrainingSettings.output_dir)
    parser.add_argument("--merged-dir", default=TrainingSettings.merged_dir)
    parser.add_argument("--epochs", type=int, default=TrainingSettings.num_train_epochs)
    parser.add_argument("--lr", type=float, default=TrainingSettings.learning_rate)
    parser.add_argument("--lora-r", type=int, default=TrainingSettings.lora_r)
    args = parser.parse_args()

    cfg = TrainingSettings(
        base_model=args.base_model,
        train_file=args.train_file,
        val_file=args.val_file,
        output_dir=args.output_dir,
        merged_dir=args.merged_dir,
        num_train_epochs=args.epochs,
        learning_rate=args.lr,
        lora_r=args.lora_r,
        lora_alpha=args.lora_r * 2,
    )
    res = run_training(cfg)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
