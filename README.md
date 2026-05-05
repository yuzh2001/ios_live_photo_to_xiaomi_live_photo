# Xiaomi HEIC

`convert_livephoto_to_xiaomi.py` 将 iPhone Live Photo 转成小米可识别的动态照片文件。

1. 诸多项目在转换的过程中，由于直接使用拷贝视频流，会导致前置摄像头的实况视频与照片方向并不对应。本项目着重修复了此问题。
2. 推荐在完成转换后，进行一轮tar压缩再传输到手机，避免各种软件传输时重写其修改时间的问题。

# Reference

- https://github.com/l2015/MoLive
- https://github.com/Serendo/LivePhoto2XiaomiPhoto
- https://github.com/AssassinJY/live_motion_photos_convert

## 说明

当前仓库保留了独立脚本实现，并参考了上述仓库的转换思路、Xiaomi 动态照片标记与时间同步方式。

# 依赖

- Python 3.12+
- `exiftool`
- `ffmpeg`
- `heif-convert`

## 用法

```bash
brew install exiftool ffmpeg heif-convert
pip install rich

python convert_livephoto_to_xiaomi.py <input_dir> [output_dir] [name_pattern] [script_dir]
```
