from pathlib import Path
from PIL import Image
import torch
import torch.nn as nn
from torchvision import models, transforms

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "best_model.pt"

IMG_SIZE = 224
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")


class AppleFujiEffNetModel:
    def __init__(self, model_path=MODEL_PATH):
        self.model_path = Path(model_path)
        self.model = None
        self.label_map = None
        self.id_to_label = None

        self.transform = transforms.Compose([
            transforms.Resize((IMG_SIZE, IMG_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225],
            ),
        ])

        self.load_model()

    def load_model(self):
        if not self.model_path.exists():
            raise FileNotFoundError(f"best_model.pt 파일을 찾을 수 없습니다: {self.model_path}")

        ckpt = torch.load(self.model_path, map_location=device)

        if not isinstance(ckpt, dict):
            raise ValueError("best_model.pt 형식이 올바르지 않습니다.")

        if "model_state" not in ckpt:
            raise ValueError("best_model.pt 안에 model_state가 없습니다.")

        if "label_map" not in ckpt:
            raise ValueError("best_model.pt 안에 label_map이 없습니다.")

        self.label_map = ckpt["label_map"]
        self.id_to_label = {int(v): str(k) for k, v in self.label_map.items()}

        num_classes = len(self.label_map)

        model = models.efficientnet_b0(weights=None)
        in_features = model.classifier[1].in_features
        model.classifier[1] = nn.Linear(in_features, num_classes)

        model.load_state_dict(ckpt["model_state"])
        model.to(device)
        model.eval()

        self.model = model

    def predict(self, image: Image.Image):
        image = image.convert("RGB")
        x = self.transform(image).unsqueeze(0).to(device)

        with torch.no_grad():
            logits = self.model(x)
            probs = torch.softmax(logits, dim=1)[0].cpu()

        pred_id = int(probs.argmax().item())
        pred_label = self.id_to_label[pred_id]
        confidence = float(probs[pred_id].item())

        prob_dict = {}
        for i, p in enumerate(probs.tolist()):
            label = self.id_to_label[int(i)]
            prob_dict[label] = float(p)

        return {
            "pred_label": pred_label,
            "confidence": confidence,
            "probabilities": prob_dict,
        }


apple_model = AppleFujiEffNetModel()


def predict_apple_fuji(image: Image.Image):
    return apple_model.predict(image)
