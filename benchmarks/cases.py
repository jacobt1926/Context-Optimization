"""Pinned task definitions. The agent only sees the prompt and a clean code snapshot."""
import json
from dataclasses import dataclass

from .study import GROUPS
from .r6 import GROUPS as R6_GROUPS


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    expected: dict
    # Offline traces only. Live agents have no access to these paths or the key.
    reads: tuple[str, ...]
    group: str = "pilot"
    anchors: tuple[str, ...] = ()

    @property
    def prompt(self):
        return ("Inspect the repository with the available tools. " + self.question
                + " Return only a JSON object with these exact keys: "
                + ", ".join(self.expected) + ". Use unqualified names unless specified.")

    def grade(self, text):
        try:
            obj = json.loads(text)
        except (ValueError, TypeError, RecursionError):
            return False
        return (isinstance(obj, dict) and obj.keys() == self.expected.keys()
                and all(type(obj[key]) is type(value) and obj[key] == value
                        for key, value in self.expected.items()))


AGENT = (
    Case("limits",
         "In the agent loop, give the integer default maximum turns and tool calls, "
         "and the test method exercising tool budget exhaustion.",
         {"turns": 10, "calls": 20, "test": "test_budget"},
         ("init_agent.py", "test_agent.py")),
    Case("dispatch",
         "Trace the recursive text search from the agent through dispatch. Give the tool name, "
         "its required argument name, its optional argument name and the default value of that argument.",
         {"tool": "search_files", "required": "query", "optional": "path", "default": "."},
         ("init_agent.py", "tool_registry.py", "tools.py")),
    Case("fixture",
         "The search test for the order-total function expects hits across two files. Give "
         "the implementation path and test path relative to the tools' root, the function name, "
         "and the integer result asserted in that fixture test.",
         {"implementation": "src/orders.py", "test": "tests/test_orders.py",
          "function": "calculate_total", "result": 5},
         ("test_dispatch.py", "tools.py", "test_repository/src/orders.py",
          "test_repository/tests/test_orders.py")),
)

LEROBOT = (
    Case("camera",
         "Trace OpenCVCamera frame rotation for the ROTATE_270 enum member. Give its configured "
         "integer value, the conversion helper name, the OpenCV constant including cv2., and "
         "the instance method that calls cv2.rotate on the processed frame.",
         {"value": -90, "helper": "get_cv2_rotation", "constant": "cv2.ROTATE_90_COUNTERCLOCKWISE",
          "method": "_postprocess_image"},
         ("src/lerobot/cameras/configs.py", "src/lerobot/cameras/utils.py",
          "src/lerobot/cameras/opencv/camera_opencv.py"),
         anchors=("ROTATE_270 = -90", "return int(cv2.ROTATE_90_COUNTERCLOCKWISE)",
                  "cv2.rotate(processed_image, self.rotation)")),
    Case("checkpoint",
         "Trace save_training_state on the main process with one non-sharded optimizer. Give "
         "the optimizer save helper name and the two paths relative to checkpoint_dir for "
         "optimizer tensors and parameter groups, using forward slashes.",
         {"helper": "save_optimizer_state", "tensors": "training_state/optimizer_state.safetensors",
          "groups": "training_state/optimizer_param_groups.json"},
         ("src/lerobot/common/train_utils.py", "src/lerobot/optim/optimizers.py",
          "src/lerobot/utils/constants.py"),
         anchors=("save_optimizer_state(optimizer, save_dir)", "save_dir / OPTIMIZER_PARAM_GROUPS",
                  'OPTIMIZER_STATE = "optimizer_state.safetensors"')),
    Case("act",
         "Trace the default ACT policy training preset on a fresh run. Give the optimizer "
         "config class, its numeric learning rate and weight decay after the preset, the field "
         "removed from kwargs by its build method, and whether a scheduler is built (boolean).",
         {"config": "AdamWConfig", "lr": 1e-5, "weight_decay": 1e-4,
          "removed": "grad_clip_norm", "scheduler": False},
         ("src/lerobot/configs/train.py", "src/lerobot/policies/act/configuration_act.py",
          "src/lerobot/optim/factory.py", "src/lerobot/optim/optimizers.py"),
         anchors=("self.optimizer = active_cfg.get_optimizer_preset()", "return AdamWConfig(",
                  "if cfg.scheduler is not None else None", "return torch.optim.AdamW(params, **kwargs)")),
)


@dataclass(frozen=True)
class Suite:
    revision: str
    roots: tuple[str, ...]
    files: int
    cases: tuple[Case, ...]


def _study_cases(groups):
    return tuple(
        Case(name, question, answer, tuple("src/lerobot/" + path for path in evidence),
             group, tuple(evidence.values()))
        for group, cases in groups.items()
        for name, question, answer, evidence in cases
    )


STUDY = _study_cases(GROUPS)
R6 = _study_cases(R6_GROUPS)
LEROBOT_REV = "53feaef37b67e8f4c23b6953e880ff535e39d6fe"
SUITES = {
    "agent": Suite("85b1188809fbf61708a6096462eca4e0eb8f6f28", (".",), 9, AGENT),
    "lerobot": Suite(LEROBOT_REV, ("src/lerobot", "tests"), 922, LEROBOT),
    "lerobot-r6": Suite(LEROBOT_REV, ("src/lerobot", "tests"), 922, R6),
    "lerobot-study": Suite(LEROBOT_REV, ("src/lerobot", "tests"), 922, STUDY),
}
