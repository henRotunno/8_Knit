from django.core.exceptions import ValidationError
from transformers import pipeline
from PIL import Image

_classifier = None

def get_classifier():
    global _classifier
    if _classifier is None:
        _classifier = pipeline("image-classification",
                               model="Falconsai/nsfw_image_detection")
    return _classifier

def validate_not_nsfw(image_file):
    img = Image.open(image_file).convert("RGB")
    scores = {r["label"]: r["score"] for r in get_classifier()(img)}
    image_file.seek(0)
    if scores.get("nsfw", 0) >= 0.7:
        raise ValidationError("That image isn't allowed as a profile picture.")