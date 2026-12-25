"""Draft comprehension study. Evidence anchors are hidden from the model.

Each distinct source is read once in the offline replay. The live agent can
inspect any Python file in the same pinned snapshot in any order.
"""

# A tuple contains an ID, a question, an answer key and one anchor per evidence file.
SHORT = (
    ("resume", "For compute_sampler_state(step=5, num_frames=33, batch_size=8, num_processes=2), "
     "give the integer epoch and start index returned.",
     {"epoch": 1, "start_index": 32},
     {"datasets/sampler.py": "epoch, batches_into_epoch = divmod(step, batches_per_epoch)"}),
    ("interpolation", "An ActionInterpolator with multiplier 3 receives a one-element tensor "
     "containing 3. After draining it, add a tensor containing 12. Give the number of outputs "
     "now available, the first scalar value (both integers) and whether emitted_policy_action "
     "is true immediately after that first get (boolean).",
     {"count": 3, "first": 6, "emitted": False},
     {"utils/action_interpolator.py": "interp = self._prev + t * (action - self._prev)"}),
    ("scaling", "Give GradScalerConfig's default initial scale, growth interval and backoff factor. "
     "Use integers for the first two and a decimal for the third.",
     {"initial": 65536, "interval": 2000, "backoff": 0.5},
     {"configs/accelerator.py": "init_scale: float = 65536.0"}),
    ("tracking", "In WandBConfig, give the default project and console strings, and booleans "
     "for enabling logging and adding tags.",
     {"project": "lerobot", "console": "wrap", "enable": False, "add_tags": True},
     {"configs/default.py": 'console: str = "wrap"'}),
    ("images", "For save_kwargs_for_path with compress_level=7, give the compression string "
     "for depth.TIFF, the integer compress_level for rgb.png, and the exception class for a .jpg.",
     {"tiff": "raw", "png": 7, "exception": "ValueError"},
     {"datasets/image_writer.py": 'return {"compression": "raw"}'}),
    ("rtc", "In RTCConfig give the mode string, execution horizon and debug_maxlen integers, "
     "and the default debug boolean.",
     {"mode": "guided", "horizon": 10, "debug_maxlen": 100, "debug": False},
     {"policies/rtc/configuration_rtc.py": 'mode: str = "guided"'}),
    ("sharding", "A ParallelismConfig has dp_replicate=2, dp_shard=-1, all else default. "
     "Give the resolved shard count, dp_world_size and is_sharded boolean for world_size=8, "
     "and the exception type if a fresh identical config resolves against world_size=7.",
     {"shards": 4, "dp_world_size": 8, "is_sharded": True, "exception": "ValueError"},
     {"configs/parallelism.py": "self.dp_shard, remainder = divmod("}),
    ("codec", "After VideoEncoderConfig(vcodec='av1') initialization, give the resolved codec "
     "and pixel format strings and integer preset and GOP size.",
     {"codec": "libsvtav1", "pixel_format": "yuv420p", "preset": 12, "gop": 2},
     {"configs/video.py": 'VIDEO_CODECS_ALIASES: dict[str, str] = {"av1": "libsvtav1"}'}),
)

PAIRED_FILES = (
    ("socket", "For a ZMQCamera with server_address='demo' and all other settings default, "
     "give the exact socket connect address, the timeout option symbol including zmq., "
     "and its configured value in milliseconds as an integer.",
     {"address": "tcp://demo:5555", "option": "zmq.RCVTIMEO", "milliseconds": 5000},
     {"cameras/zmq/configuration_zmq.py": "timeout_ms: int = 5000",
      "cameras/zmq/camera_zmq.py": "self.socket.setsockopt(zmq.RCVTIMEO, self.timeout_ms)"}),
    ("depth", "Trace quantize_depth with input_unit='auto'. Give the inferred unit strings for "
     "uint16 and float32, the integer upper clipping bound and output array dtype name without np.",
     {"uint16": "mm", "float32": "m", "maximum": 4095, "dtype": "uint16"},
     {"datasets/depth_utils.py": "clip(0, DEPTH_QMAX).astype(np.uint16",
      "configs/video.py": "DEPTH_QMAX: int = (1 << DEPTH_QUANT_BITS) - 1"}),
    ("connection", "Trace check_if_not_connected and check_if_already_connected. Give the "
     "exception each raises on guard failure and the shared direct base class.",
     {"disconnected": "DeviceNotConnectedError", "connected": "DeviceAlreadyConnectedError",
      "base": "ConnectionError"},
     {"utils/decorators.py": "raise DeviceAlreadyConnectedError(",
      "utils/errors.py": "class DeviceNotConnectedError(ConnectionError)"}),
    ("evaluation", "Given otherwise valid training settings, give the DatasetConfig default "
     "eval_split as a decimal, the TrainPipelineConfig default eval_steps as an integer, "
     "and the exception class when setting only eval_steps to 50 during validation.",
     {"split": 0.0, "steps": 0, "exception": "ValueError"},
     {"configs/default.py": "eval_split: float = 0.0",
      "configs/train.py": "self.eval_steps > 0 and self.dataset.eval_split == 0.0"}),
    ("frames", "Compare the declared DatasetConfig.return_uint8 default with the explicit "
     "values passed by make_dataset to its single-repo map and streaming constructors. "
     "Give three booleans.",
     {"declared": False, "map": True, "stream": True},
     {"configs/default.py": "return_uint8: bool = False", "datasets/factory.py": "return_uint8=True"}),
    ("storage", "In make_dataset, give the storage format string supported by streaming, "
     "the exception type when streaming with 'lance' metadata, and the concrete dataset class "
     "constructed for supported streaming.",
     {"format": "lerobot", "exception": "ValueError", "dataset": "StreamingLeRobotDataset"},
     {"datasets/storage.py": 'DEFAULT_STORAGE_FORMAT = "lerobot"',
      "datasets/factory.py": "cfg.dataset.streaming and ds_meta.storage_format != DEFAULT_STORAGE_FORMAT"}),
    ("features", "For PreTrainedConfig feature accessors, give the exact resolved key strings "
     "required for robot state and action, and the FeatureType member name used for image features.",
     {"state": "observation.state", "action": "action", "image_type": "VISUAL"},
     {"configs/policies.py": "ft_name == OBS_STATE", "utils/constants.py": 'OBS_STATE = OBS_STR + ".state"'}),
    ("compile", "For the training compile setting, give its default backend string, the "
     "regional boolean and the name of the TrainPipelineConfig method that directly raises "
     "when enabled, plus the exception class.",
     {"backend": "inductor", "regional": True, "method": "_validate_distributed", "exception": "ValueError"},
     {"configs/accelerator.py": 'backend: str = "inductor"',
      "configs/train.py": "if self.accelerator.compile.enabled:"}),
)

LONG = (
    ("calibration", "Follow make_robot_from_config for type so101_follower with id lab. "
     "Give the constructor alias used in that branch, its underlying class name, and the "
     "default calibration file path relative to HF_LEROBOT_CALIBRATION with forward slashes.",
     {"alias": "SO101Follower", "implementation": "SOFollower", "path": "robots/so_follower/lab.json"},
     {"robots/utils.py": "return SO101Follower(config)",
      "robots/so_follower/so_follower.py": 'name = "so_follower"',
      "robots/robot.py": "HF_LEROBOT_CALIBRATION / ROBOTS / self.name",
      "utils/constants.py": 'ROBOTS = "robots"'}),
    ("leader", "Trace the so100_leader branch of the teleoperator factory to get_action. "
     "Give the constructor alias, underlying class, register string read by sync_read, "
     "default integer num_retry and exception class if called while disconnected.",
     {"alias": "SO100Leader", "implementation": "SOLeader", "register": "Present_Position",
      "retries": 2, "exception": "DeviceNotConnectedError"},
     {"teleoperators/utils.py": "return SO100Leader(config)",
      "teleoperators/so_leader/so_leader.py": "SO100Leader = SOLeader",
      "teleoperators/so_leader/config_so_leader.py": "num_read_retries: int = 2",
      "utils/decorators.py": "raise DeviceNotConnectedError("}),
    ("realsense", "Follow the camera factory's Intel RealSense branch. Give the registered type "
     "string, constructed class, whether depth defaults on, the explicit depth format symbol "
     "including rs.format. when enabled with fixed resolution and fps, and the integer "
     "default timeout in milliseconds for read_depth.",
     {"type": "intelrealsense", "camera": "RealSenseCamera", "enabled": False,
      "format": "rs.format.z16", "timeout": 200},
     {"cameras/utils.py": "RealSenseCamera(cfg)",
      "cameras/realsense/configuration_realsense.py": "use_depth: bool = False",
      "cameras/realsense/camera_realsense.py": "rs.format.z16"}),
    ("streaming", "Trace the streaming dataset factory with standard training defaults apart "
     "from enabling streaming. Give the integer seed passed normally, the integer fallback "
     "if the training seed is None, the sampling strategy's serialized value and the integer "
     "number of decode threads passed.",
     {"seed": 1000, "fallback": 42, "strategy": "remaining", "threads": 2},
     {"datasets/factory.py": "seed=cfg.seed if cfg.seed is not None else DEFAULT_STREAMING_SEED",
      "configs/train.py": "seed: int | None = 1000",
      "datasets/streaming_dataset.py": "DEFAULT_STREAMING_SEED = 42",
      "configs/default.py": "streaming_decode_threads: int = 2",
      "streaming/episode_pool.py": 'REMAINING = "remaining"'}),
    ("diffusion_frames", "Trace default DiffusionConfig through the training script's map-style "
     "sampler for one episode with bounds [0,100) and no index remap. Give the sampler class, "
     "integer number of trailing frames actually dropped, integer remaining count, and integer "
     "result of the formula in the comment beside that configuration field.",
     {"sampler": "EpisodeAwareSampler", "dropped": 7, "remaining": 93, "formula": 31},
     {"policies/diffusion/configuration_diffusion.py": "drop_n_last_frames: int = 7",
      "scripts/lerobot_train.py": 'drop_n_last_frames=getattr(active_cfg, "drop_n_last_frames", 0)',
      "datasets/sampler.py": "lengths = to_indices - drop_n_last_frames - starts"}),
    ("postprocess", "Trace the default Diffusion postprocessor from its policy-specific factory. "
     "Give the shared factory it directly calls, the postprocessing pipeline's string name, "
     "ACTION normalization enum member name, and both output step class names in order.",
     {"factory": "make_default_pre_post_processors", "pipeline": "policy_postprocessor",
      "normalization": "MIN_MAX", "first": "UnnormalizerProcessorStep", "second": "DeviceProcessorStep"},
     {"policies/diffusion/processor_diffusion.py": "return make_default_pre_post_processors(",
      "processor/factory.py": "output_steps=[s.unnormalize, s.to_cpu]",
      "policies/diffusion/configuration_diffusion.py": '"ACTION": NormalizationMode.MIN_MAX',
      "utils/constants.py": 'POLICY_POSTPROCESSOR_DEFAULT_NAME = "policy_postprocessor"'}),
    ("schedule", "Follow the default Diffusion training preset through make_optimizer_and_scheduler "
     "on a fresh run. For the learning-rate scheduler give the config class, schedule name, "
     "integer warmup steps, integer training steps passed to build, and fully qualified external "
     "function called by build.",
     {"config": "DiffuserSchedulerConfig", "name": "cosine", "warmup": 500, "steps": 100000,
      "function": "diffusers.optimization.get_scheduler"},
     {"policies/diffusion/configuration_diffusion.py": "return DiffuserSchedulerConfig(",
      "configs/train.py": "steps: int = 100_000", "optim/factory.py": "cfg.scheduler.build(optimizer, cfg.steps)",
      "optim/schedulers.py": "from diffusers.optimization import get_scheduler"}),
    ("parallel", "Starting from the TrainPipelineConfig default nested parallelism and accelerator "
     "configs, resolve world_size=4 and build the accelerator with mixed_precision changed to "
     "fp16. Give dp_replicate as an integer, both kwargs handler class names in append order, "
     "and the gradient accumulation plugin's sync_with_dataloader boolean.",
     {"replicas": 4, "first": "DistributedDataParallelKwargs", "second": "GradScalerKwargs", "sync": False},
     {"configs/train.py": "parallelism: ParallelismConfig = field(default_factory=ParallelismConfig)",
      "configs/parallelism.py": "self.dp_replicate = world_size",
      "configs/accelerator.py": "handlers.append(self.grad_scaler.build_kwargs_handler())"}),
)

GROUPS = {"single": SHORT, "two-file": PAIRED_FILES, "multi": LONG}
