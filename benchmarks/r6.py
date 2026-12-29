"""Fresh R6 development questions. Evidence paths are for scripted replay only."""

GROUPS = {
    "single": (
        ("ema_limits", "In EMAConfig, give the default power and max decay as decimals, "
         "the use_for_eval boolean, and the exception class raised by decay=0.5 with min_decay=0.1.",
         {"power": 0.75, "maximum": 0.9999, "evaluate": True, "error": "ValueError"},
         {"configs/default.py": "self.min_decay != 0.0 or self.max_decay != 0.9999"}),
        ("ddp_flags", "Which unqualified handler class does DDPConfig.build_kwargs_handler construct? "
         "Give its default find_unused_parameters, gradient as bucket view and static_graph booleans.",
         {"handler": "DistributedDataParallelKwargs", "unused": True, "view": False, "static": False},
         {"configs/accelerator.py": "gradient_as_bucket_view=self.gradient_as_bucket_view"}),
        ("execution", "In remote inference ExecutionConfig, give the default action_fps, "
         "action deadline and idle timeout in seconds (all decimals), and warmup_calls as an integer.",
         {"fps": 30.0, "deadline": 5.0, "idle": 10.0, "warmup": 2},
         {"remote_inference/configs.py": "action_deadline_s: float = 5.0"}),
        ("record_ui", "In the recording CLI RecordConfig, what are the default display_mode string, "
         "display_compressed_images and play_sounds booleans? Give the exception class for missing teleop.",
         {"mode": "rerun", "compressed": False, "sounds": True, "error": "ValueError"},
         {"scripts/lerobot_record.py": "if self.teleop is None:"}),
    ),
    "two-file": (
        ("vq_boundary", "For the default VQBeTConfig scheduler preset built with 100000 training steps, "
         "give the scheduler config class and the learning-rate multipliers as decimals "
         "at current_step 19999, 20000 and 20250.",
         {"config": "VQBeTSchedulerConfig", "before": 1.0, "boundary": 0.0, "later": 0.5},
         {"policies/vqbet/configuration_vqbet.py": "num_vqvae_training_steps=self.n_vqvae_training_steps",
          "optim/schedulers.py": "adjusted_step = current_step - self.num_vqvae_training_steps"}),
        ("tdmpc_adam", "For the TDMPCConfig optimizer preset give the fully qualified torch optimizer "
         "built and the effective lr, eps and weight_decay as decimals.",
         {"optimizer": "torch.optim.Adam", "lr": 0.0003, "eps": 1e-8, "weight_decay": 0.0},
         {"policies/tdmpc/configuration_tdmpc.py": "return AdamConfig(lr=self.optimizer_lr)",
          "optim/optimizers.py": "return torch.optim.Adam(params, **kwargs)"}),
        ("augment", "For DatasetConfig.image_transforms give its default factory class, "
         "whether transforms are enabled, the backend string and the integer GPU chunk size.",
         {"factory": "ImageTransformsConfig", "enabled": False, "backend": "dataloader", "chunk": 32},
         {"configs/default.py": "image_transforms: ImageTransformsConfig = field(default_factory=ImageTransformsConfig)",
          "transforms/transforms.py": "gpu_chunk_size: int | None = 32"}),
        ("record_timer", "For a fresh recording CLI session, give the timer class constructed with "
         "cfg.dataset.fps, the default integer FPS, and the integer episode and reset durations in seconds.",
         {"timer": "CycleTimer", "fps": 30, "episode": 60, "reset": 60},
         {"scripts/lerobot_record.py": "timer = CycleTimer(cfg.dataset.fps)",
          "configs/dataset.py": "episode_time_s: int | float = 60"}),
    ),
    "multi": (
        ("koch_modes", "Follow make_robot_from_config for koch_follower. Give the returned class, "
         "the use_degrees default boolean, body and gripper normalization enum member names "
         "and the integer gripper motor ID.",
         {"robot": "KochFollower", "degrees": False, "body": "RANGE_M100_100", "grip": "RANGE_0_100", "id": 6},
         {"robots/utils.py": "return KochFollower(config)",
          "robots/koch_follower/config_koch_follower.py": "use_degrees: bool = False",
          "robots/koch_follower/koch_follower.py": '"gripper": Motor(6, "xl330-m288", MotorNormMode.RANGE_0_100)'}),
        ("opencv_backend", "Trace the default OpenCVCameraConfig backend into camera connection. "
         "Give its enum member name, integer value, the qualified cv2 capture constructor and the "
         "exact platform.system() string that causes FOURCC to be validated after size and FPS.",
         {"member": "ANY", "value": 0, "constructor": "cv2.VideoCapture", "platform": "Windows"},
         {"cameras/opencv/configuration_opencv.py": "backend: Cv2Backends = Cv2Backends.ANY",
          "cameras/configs.py": "ANY = 0",
          "cameras/opencv/camera_opencv.py": 'set_fourcc_after_size_and_fps = platform.system() == "Windows"'}),
        ("smol_tokens", "Trace default SmolVLA task tokenization. Give the configured integer maximum "
         "length, padding strategy, padding side and resolved observation key strings for task tokens "
         "and their attention mask.",
         {"length": 48, "padding": "longest", "side": "right",
          "tokens": "observation.language.tokens", "mask": "observation.language.attention_mask"},
         {"policies/smolvla/configuration_smolvla.py": 'pad_language_to: str = "longest"',
          "policies/smolvla/processor_smolvla.py": "max_length=config.tokenizer_max_length",
          "processor/tokenizer_processor.py": 'new_observation[OBS_LANGUAGE_TOKENS] = tokenized_prompt["input_ids"]',
          "utils/constants.py": 'OBS_LANGUAGE_ATTENTION_MASK = OBS_LANGUAGE + ".attention_mask"'}),
        ("short_schedule", "Follow a fresh SmolVLA training run with steps=15000 and the default policy "
         "preset through make_optimizer_and_scheduler. Give the scheduler config class, the training "
         "steps passed to build, original decay steps, effective warmup steps and effective decay steps "
         "(all counts as integers).",
         {"config": "CosineDecayWithWarmupSchedulerConfig", "steps": 15000, "original": 30000,
          "warmup": 500, "decay": 15000},
         {"configs/train.py": "self.scheduler = active_cfg.get_scheduler_preset()",
          "policies/smolvla/configuration_smolvla.py": "num_decay_steps=self.scheduler_decay_steps",
          "optim/factory.py": "cfg.scheduler.build(optimizer, cfg.steps)",
          "optim/schedulers.py": "actual_warmup_steps = int(self.num_warmup_steps * scale_factor)"}),
    ),
}
