#!/usr/bin/env python3

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


PHOTO_EXTS = [".heic", ".HEIC", ".jpg", ".jpeg", ".JPG", ".JPEG"]
VIDEO_EXTS = [".mov", ".MOV"]

MI_CONFIG = r"""#------------------------------------------------------------------------------
# File:         example.config
#
# Description:  Example user configuration file for Image::ExifTool
#
# Notes:        This example file shows how to define your own shortcuts and
#               add new EXIF, IPTC, XMP, PNG, MIE and Composite tags, as well
#               as how to specify preferred lenses for the LensID tag, and
#               define new file types and default ExifTool option values.
#
#               Note that unknown tags may be extracted even if they aren't
#               defined, but tags must be defined to be written.  Also note
#               that it is possible to override an existing tag definition
#               with a user-defined tag.
#
#               To activate this file, rename it to ".ExifTool_config" and
#               place it in your home directory or the exiftool application
#               directory.  (On Mac and some Windows systems this must be done
#               via the command line since the GUI's may not allow filenames to
#               begin with a dot.  Use the "rename" command in Windows or "mv"
#               on the Mac.)  This causes ExifTool to automatically load the
#               file when run.  Your home directory is determined by the first
#               defined of the following environment variables:
#
#                   1.  EXIFTOOL_HOME
#                   2.  HOME
#                   3.  HOMEDRIVE + HOMEPATH
#                   4.  (the current directory)
#
#               Alternatively, the -config option of the exiftool application
#               may be used to load a specific configuration file (note that
#               this must be the first option on the command line):
#
#                   exiftool -config example.config ...
#
#               This example file defines the following 16 new tags as well as
#               a number of Shortcut and Composite tags:
#
#                   1.  EXIF:NewEXIFTag
#                   2.  GPS:GPSPitch
#                   3.  GPS:GPSRoll
#                   4.  IPTC:NewIPTCTag
#                   5.  XMP-xmp:NewXMPxmpTag
#                   6.  XMP-exif:GPSPitch
#                   7.  XMP-exif:GPSRoll
#                   8.  XMP-xxx:NewXMPxxxTag1
#                   9.  XMP-xxx:NewXMPxxxTag2
#                  10.  XMP-xxx:NewXMPxxxTag3
#                  11.  XMP-xxx:NewXMPxxxStruct
#                  12.  PNG:NewPngTag1
#                  13.  PNG:NewPngTag2
#                  14.  PNG:NewPngTag3
#                  15.  MIE-Meta:NewMieTag1
#                  16.  MIE-Test:NewMieTag2
#
#               For detailed information on the definition of tag tables and
#               tag information hashes, see lib/Image/ExifTool/README.
#------------------------------------------------------------------------------

%Image::ExifTool::UserDefined::Shortcuts = (
    MyShortcut => ['exif:createdate','exposuretime','aperture'],
    MyAlias => 'FocalLengthIn35mmFormat',
);

%Image::ExifTool::UserDefined = (
    'Image::ExifTool::Exif::Main' => {
        0x8897 => {
            Name => 'MVIMG',
            Writable => 'int8u',
        },
    },
    'Image::ExifTool::GPS::Main' => {
        0xd000 => {
            Name => 'GPSPitch',
            Writable => 'rational64s',
        },
        0xd001 => {
            Name => 'GPSRoll',
            Writable => 'rational64s',
        },
    },
    'Image::ExifTool::IPTC::ApplicationRecord' => {
        160 => {
            Name => 'NewIPTCTag',
            Format => 'string[0,16]',
        },
    },
    'Image::ExifTool::XMP::xmp' => {
        NewXMPxmpTag => { Groups => { 2 => 'Author' } },
    },
    'Image::ExifTool::XMP::exif' => {
        GPSPitch => { Writable => 'rational', Groups => { 2 => 'Location' } },
        GPSRoll  => { Writable => 'rational', Groups => { 2 => 'Location' } },
    },
    'Image::ExifTool::XMP::Main' => {
        xxx => {
            SubDirectory => {
                TagTable => 'Image::ExifTool::UserDefined::xxx',
            },
        },
    },
    'Image::ExifTool::PNG::TextualData' => {
        NewPngTag1 => { },
        NewPngTag2 => { iTXt => 1 },
        NewPngTag3 => { },
    },
    'Image::ExifTool::MIE::Meta' => {
        NewMieTag1 => {
            Writable => 'rational64u',
            Units => [ 'cm', 'in' ],
        },
        Test => {
            SubDirectory => {
                TagTable => 'Image::ExifTool::UserDefined::MIETest',
                DirName => 'MIE-Test',
            },
        },
    },
    'Image::ExifTool::Composite' => {
        BaseName => {
            Require => {
                0 => 'FileName',
            },
            ValueConv => '$val[0] =~ /(.*)\\./ ? $1 : $val[0]',
        },
        FileExtension => {
            Require => 'FileName',
            ValueConv => '$val=~/\.([^.]*)$/; $1',
        },
        CircleOfConfusion => {
            Require => 'ScaleFactor35efl',
            Groups => { 2 => 'Camera' },
            ValueConv => 'sqrt(24*24+36*36) / ($val * 1750)',
            PrintConv => 'sprintf("%.3f mm",$val)',
        },
        FileTypeDescription => {
            Require => 'FileType',
            ValueConv => 'GetFileType($val,1) || $val',
        },
        PhysicalImageSize => {
            Require => {
                0 => 'ImageWidth',
                1 => 'ImageHeight',
                2 => 'XResolution',
                3 => 'YResolution',
                4 => 'ResolutionUnit',
            },
            ValueConv => '$val[0]/$val[2] . " " . $val[1]/$val[3]',
            PrintConv => 'sprintf("%.1fx%.1f $prt[4]", split(" ",$val))',
        },
    },
);
"""


@dataclass
class TaskResult:
    kind: str
    name: str
    output_name: str | None = None
    message: str | None = None


@dataclass
class VideoTransform:
    needs_reencode: bool = False
    filters: tuple[str, ...] = ()


def log(message: str) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    print(f"[{now}] {message}")


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def first_existing(base: Path, exts: list[str]) -> Path | None:
    for ext in exts:
        candidate = base.with_suffix(ext)
        if candidate.exists():
            return candidate
    return None


def file_mime(path: Path) -> str:
    result = run(["file", "-b", "--mime-type", str(path)])
    return result.stdout.strip()


def exif_value(path: Path, tag: str, extra: list[str] | None = None) -> str:
    cmd = ["exiftool"]
    if extra:
        cmd.extend(extra)
    cmd.extend(["-s3", f"-{tag}", str(path)])
    result = run(cmd, check=False)
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def parse_displaymatrix_filter(displaymatrix: str) -> tuple[str, ...]:
    rows = [line.split(":", 1)[1].split() for line in displaymatrix.strip().splitlines() if ":" in line]
    if len(rows) < 2 or len(rows[0]) < 2 or len(rows[1]) < 2:
        return ()

    try:
        scale_x = int(rows[0][0])
        skew_x = int(rows[0][1])
        skew_y = int(rows[1][0])
        scale_y = int(rows[1][1])
    except ValueError:
        return ()

    filters: list[str] = []
    if scale_x > 0 and scale_y < 0 and skew_x == 0 and skew_y == 0:
        filters.append("vflip")
    if scale_x < 0 and scale_y > 0 and skew_x == 0 and skew_y == 0:
        filters.append("hflip")
    return tuple(filters)


def detect_video_transform(path: Path) -> VideoTransform:
    result = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream_side_data=rotation,displaymatrix",
            "-of",
            "json",
            str(path),
        ],
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return VideoTransform()

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return VideoTransform()

    streams = payload.get("streams") or []
    if not streams:
        return VideoTransform()

    side_data_list = streams[0].get("side_data_list") or []
    for side_data in side_data_list:
        displaymatrix = side_data.get("displaymatrix")
        if not displaymatrix:
            continue
        filters = parse_displaymatrix_filter(displaymatrix)
        if filters:
            return VideoTransform(needs_reencode=True, filters=filters)

    return VideoTransform()


def parse_datetime(raw: str) -> None:
    formats = (
        "%Y:%m:%d %H:%M:%S",
        "%Y:%m:%d %H:%M:%S%z",
        "%Y:%m:%d %H:%M:%S.%f",
        "%Y:%m:%d %H:%M:%S.%f%z",
    )
    for fmt in formats:
        try:
            datetime.strptime(raw, fmt)
            return
        except ValueError:
            continue
    raise ValueError(f"unsupported datetime format: {raw}")


def format_setfile_datetime(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%m/%d/%Y %H:%M:%S")


def stat_times(path: Path) -> tuple[float, float, float]:
    path_stat = path.stat()
    return (path_stat.st_birthtime, path_stat.st_atime, path_stat.st_mtime)


def apply_file_times(target: Path, source: Path | None = None, *, times: tuple[float, float, float] | None = None) -> None:
    if times is None:
        if source is None:
            raise ValueError("source or times is required")
        times = stat_times(source)
    birthtime, atime, mtime = times
    setfile_dt = format_setfile_datetime(birthtime)
    run(["SetFile", "-d", setfile_dt, str(target)])
    os.utime(target, (atime, birthtime))


def process_one(base: Path, output_dir: Path, script_dir: Path, temp_root: Path) -> TaskResult:
    video = first_existing(base, VIDEO_EXTS)
    photo = first_existing(base, PHOTO_EXTS)

    if video is not None:
        heic_photo = first_existing(base, [".heic", ".HEIC"])
        if heic_photo is not None:
            photo = heic_photo

    if photo and video:
        log(f"处理实况照片: {photo.name} + {video.name}")
    elif photo:
        photo_times = stat_times(photo)
        out_path = output_dir / photo.name
        shutil.move(str(photo), str(out_path))
        apply_file_times(out_path, times=photo_times)
        return TaskResult("image", photo.name)
    elif video:
        video_times = stat_times(video)
        out_path = output_dir / video.name
        shutil.move(str(video), str(out_path))
        apply_file_times(out_path, times=video_times)
        return TaskResult("video", video.name)
    else:
        return TaskResult("skip", base.name)

    worker_tmp = Path(tempfile.mkdtemp(prefix="worker-", dir=temp_root))
    converted = False
    photo_for_concat = photo

    try:
        mime = file_mime(photo)
        if mime in {"image/heic", "image/heif"}:
            converted_photo = worker_tmp / f"{base.name}.jpg"
            run(["heif-convert", str(photo), str(converted_photo)])
            photo_for_concat = converted_photo
            converted = True

        temp_video = worker_tmp / f"{video.name}.mp4"
        video_transform = detect_video_transform(video)
        ffmpeg_cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video),
            "-map_metadata",
            "0",
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
        ]
        if video_transform.needs_reencode:
            ffmpeg_cmd.extend(
                [
                    "-vf",
                    ",".join(video_transform.filters),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "18",
                    "-preset",
                    "medium",
                ]
            )
        else:
            ffmpeg_cmd.extend(["-c:v", "copy"])

        ffmpeg_cmd.extend(["-c:a", "aac", "-y", str(temp_video)])
        run(ffmpeg_cmd)

        dt = exif_value(photo_for_concat, "DateTimeOriginal")
        if not dt:
            dt = exif_value(photo_for_concat, "CreateDate")
        if not dt:
            dt = exif_value(photo_for_concat, "FileModifyDate", ["-d", "%Y:%m:%d %H:%M:%S"])
        if not dt:
            return TaskResult("error", photo.name, message="无法读取拍摄时间")
        parse_datetime(dt)

        out_path = output_dir / f"MVIMG_{base.name}.jpg"
        with out_path.open("wb") as out_f, photo_for_concat.open("rb") as photo_f, temp_video.open("rb") as video_f:
            out_f.write(photo_f.read())
            out_f.write(video_f.read())

        video_len = temp_video.stat().st_size
        config_file = worker_tmp / "mi.config"
        config_file.write_text(MI_CONFIG, encoding="utf-8")
        exif_cmd = [
            "exiftool",
            "-config",
            str(config_file),
            "-MVIMG=1",
            "-MicroVideo=1",
            "-MicroVideoVersion=1",
            "-MicroVideoPresentationTimestampUs=15000",
            f"-MicroVideoOffset={video_len}",
            "-n",
            "-overwrite_original",
        ]
        if converted:
            exif_cmd.extend(["-Orientation=1"])
        exif_cmd.append(str(out_path))
        run(exif_cmd)
        apply_file_times(out_path, photo)
        return TaskResult("pair", base.name, output_name=out_path.name)
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.strip() or exc.stdout.strip() or "命令执行失败"
        return TaskResult("error", base.name, message=message)
    finally:
        shutil.rmtree(worker_tmp, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_dir")
    parser.add_argument("output_dir", nargs="?")
    parser.add_argument("name_pattern", nargs="?", default="*")
    parser.add_argument("script_dir", nargs="?")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 2))))
    args = parser.parse_args()

    if args.jobs < 1:
        print("--jobs 需要是正整数", file=sys.stderr)
        return 1

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve() if args.output_dir else (input_dir / "converted")
    output_dir.mkdir(parents=True, exist_ok=True)
    script_dir = Path(args.script_dir).resolve() if args.script_dir else Path(__file__).resolve().parent

    for cmd in ("exiftool", "ffmpeg", "heif-convert", "file", "SetFile"):
        if shutil.which(cmd) is None:
            print(f"缺少 {cmd}", file=sys.stderr)
            return 1

    bases: set[Path] = set()
    for ext in PHOTO_EXTS + VIDEO_EXTS:
        for path in input_dir.glob(f"{args.name_pattern}{ext}"):
            bases.add(path.with_suffix(""))

    if not bases:
        log(f"未发现符合模式 {args.name_pattern} 的候选文件")
        return 0

    ordered_bases = sorted(bases)
    total = len(ordered_bases)
    temp_root = Path(tempfile.mkdtemp(prefix="livephoto2xiaomi-"))
    done = 0

    pair_count = 0
    image_count = 0
    video_count = 0
    skip_count = 0
    error_count = 0

    try:
        log(f"使用 {args.jobs} 个并发任务")
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as executor:
            future_map = {
                executor.submit(process_one, base, output_dir, script_dir, temp_root): base
                for base in ordered_bases
            }
            for future in concurrent.futures.as_completed(future_map):
                result = future.result()
                if result.kind == "pair":
                    pair_count += 1
                    log(f"已生成动态照片: {result.output_name}")
                elif result.kind == "image":
                    image_count += 1
                    log(f"仅发现图片，已复制: {result.name}")
                elif result.kind == "video":
                    video_count += 1
                    log(f"仅发现视频，已复制: {result.name}")
                elif result.kind == "error":
                    error_count += 1
                    log(f"处理失败: {result.name} - {result.message}")
                else:
                    skip_count += 1

                done += 1
                print(f"进度: {done}/{total}")
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)

    log(
        f"完成: 动态照片 {pair_count}，复制图片 {image_count}，复制视频 {video_count}，跳过 {skip_count}，失败 {error_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
