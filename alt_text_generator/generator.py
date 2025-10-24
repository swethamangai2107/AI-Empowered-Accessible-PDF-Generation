import os
import base64
import io
from PIL import Image
from transformers import BlipProcessor, BlipForConditionalGeneration
import torch
from bs4 import BeautifulSoup

# === BLIP model loading ===
MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "blip_model")
processor = None
model = None

def get_blip_model():
    global processor, model
    if processor is None or model is None:
        processor = BlipProcessor.from_pretrained(MODEL_PATH)
        model = BlipForConditionalGeneration.from_pretrained(MODEL_PATH).to(
            torch.device("cuda" if torch.cuda.is_available() else "cpu"))
    return processor, model

def generate_caption_from_base64(base64_str: str) -> str:
    processor, model = get_blip_model()
    try:
        if base64_str.startswith("data:image"):
            base64_str = base64_str.split(",", 1)[1]
        image_data = base64.b64decode(base64_str)
        img = Image.open(io.BytesIO(image_data)).convert("RGB")
    except Exception:
        return "Image (unreadable for captioning)"
    inputs = processor(images=img, return_tensors="pt").to(model.device)
    out = model.generate(**inputs)
    caption = processor.decode(out[0], skip_special_tokens=True)
    return caption

def generate_caption_from_file(image_path: str) -> str:
    processor, model = get_blip_model()
    try:
        img = Image.open(image_path).convert("RGB")
    except Exception:
        return "Image (unreadable for captioning)"
    inputs = processor(images=img, return_tensors="pt").to(model.device)
    out = model.generate(**inputs)
    caption = processor.decode(out[0], skip_special_tokens=True)
    return caption

def add_alt_text_to_html(html: str, image_base_path: str = '') -> str:
    soup = BeautifulSoup(html, "html.parser")
    for img in soup.find_all("img"):
        alt = img.get("alt", "")
        if alt and alt.strip():
            print(f"🔎 Skipping image with existing alt: {alt}")
            continue
        img_src = img.get("src", "")
        alt_text = "Image"
        if img_src.startswith("data:image/"):
            try:
                alt_text = generate_caption_from_base64(img_src)
            except Exception:
                alt_text = "Image"
        elif img_src:
            img_path = img_src if os.path.isabs(img_src) else os.path.join(image_base_path, img_src)
            if os.path.exists(img_path):
                try:
                    alt_text = generate_caption_from_file(img_path)
                except Exception:
                    alt_text = "Image"
        img["alt"] = alt_text
    return str(soup)
