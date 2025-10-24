from langdetect import detect, DetectorFactory

DetectorFactory.seed = 0  # For consistency

def detect_language(text):
    try:
        return detect(text)
    except Exception:
        return "en"  # fallback to English if detection fails