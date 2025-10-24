import os
import re
from bs4 import BeautifulSoup, NavigableString
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
import torch

MODEL_PATH = r"D:\\accessiblity pdf final\\flan_t5_base"
_tokenizer = None
_model = None
_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

def get_flan_t5():
    global _tokenizer, _model
    if _tokenizer is None or _model is None:
        print("📥 Loading FLAN-T5 model from:", MODEL_PATH)
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH)
        _model = AutoModelForSeq2SeqLM.from_pretrained(MODEL_PATH).to(_device)
        _model.eval()
    return _tokenizer, _model

UNCLEAR_LINK_PATTERNS = [
    r"^\s*click\s*here\s*[\W_]*$",
    r"^\s*this\s*(site|link)?[\W_]*$",
    r"^\s*read\s*more[\W_]*$",
    r"^\s*more[\W_]*$",
    r"^\s*see\s*(this|here)?[\W_]*$",
    r"^\s*check\s*this[\W_]*$",
]

def is_unclear_link_text(text):
    text = text.strip().lower()
    return any(re.match(p, text) for p in UNCLEAR_LINK_PATTERNS)

def flan_t5_rewrite_link(link_text, href, context):
    tokenizer, model = get_flan_t5()
    prompt = (
        f"Rewrite the following anchor text to be clear and descriptive.\n"
        f"Avoid using vague phrases like 'click here'.\n\n"
        f"Anchor text: {link_text}\n"
        f"URL: {href}\n"
        f"Context: {context}\n\n"
        f"Only return the improved anchor text."
    )
    inputs = tokenizer(prompt, return_tensors="pt").to(_device)
    with torch.no_grad():
        outputs = model.generate(**inputs, max_new_tokens=24)
    rewritten = tokenizer.decode(outputs[0], skip_special_tokens=True)
    final = rewritten.strip()
    if final and final.lower() != link_text.lower():
        print(f"🔗 Rewrote: '{link_text}' ➜ '{final}'")
    return final if final else link_text

def rewrite_links_for_clarity(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        link_text = a.get_text(strip=True)
        if is_unclear_link_text(link_text):
            context = a.parent.get_text(separator=" ", strip=True) if a.parent else ""
            new_text = flan_t5_rewrite_link(link_text, a['href'], context)
            a.clear()
            a.append(NavigableString(new_text))
    return str(soup)
