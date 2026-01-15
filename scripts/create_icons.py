# -*- coding: utf-8 -*-
"""
生成图标文件

使用Pillow库创建.ico格式的应用程序图标。
"""

import os
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False
    print("正在安装 Pillow...")
    os.system("pip install Pillow -q")
    from PIL import Image, ImageDraw, ImageFont


def create_icon(size: int, color: tuple, output_path: Path):
    """创建指定尺寸的图标

    Args:
        size: 图标尺寸
        color: RGB颜色
        output_path: 输出路径
    """
    # 创建图像
    img = Image.new('RGB', (size, size), color)
    draw = ImageDraw.Draw(img)

    # 绘制圆形背景
    margin = size // 16
    radius = size // 2 - margin
    center = size // 2

    # 绘制外圈
    draw.ellipse([margin, margin, size - margin, size - margin],
                 fill=(38, 198, 218), outline=(255, 255, 255), width=size // 32)

    # 绘制内圈
    inner_margin = size // 6
    draw.ellipse([inner_margin, inner_margin, size - inner_margin, size - inner_margin],
                 fill=color, outline=(255, 255, 255), width=size // 64)

    # 绘制"日志"波浪符号
    wave_color = (255, 255, 255)
    wave_width = size // 3
    wave_height = size // 12
    wave_y = center + size // 8

    for i in range(wave_width + 1):
        x = center - wave_width // 2 + i
        # 简单的正弦波
        import math
        normalized = i / wave_width
        y = wave_y + int(wave_height * 0.3 * math.sin(normalized * math.pi * 2) * math.exp(-2 * (normalized - 0.5) ** 2))
        draw.ellipse([x - 1, y - 1, x + 1, y + 1], fill=wave_color)

    img.save(output_path)
    print(f"[OK] 已创建: {output_path.name} ({size}x{size})")


def create_ico_file(sizes: list, output_path: Path):
    """创建多尺寸ICO文件

    Args:
        sizes: 尺寸列表
        output_path: 输出路径
    """
    from PIL import Image, ImageDraw, ImageFont
    import math

    images = []

    # 正常状态（绿色主题）
    main_color = (76, 175, 80)  # 绿色

    for size in sizes:
        # 创建临时图像
        img = Image.new('RGB', (size, size), (38, 50, 56))
        draw = ImageDraw.Draw(img)

        margin = size // 16

        # 绘制圆角矩形背景
        from PIL import ImageDraw
        radius = size // 8

        # 简单的圆角矩形（用多个矩形模拟）
        draw.rectangle([margin, margin, size - margin, size - margin],
                      fill=(38, 50, 56))
        draw.ellipse([margin, margin, margin + radius * 2, margin + radius * 2], fill=(76, 175, 80))
        draw.ellipse([size - margin - radius * 2, margin, size - margin, margin + radius * 2], fill=(76, 175, 80))
        draw.ellipse([margin, size - margin - radius * 2, margin + radius * 2, size - margin], fill=(76, 175, 80))
        draw.ellipse([size - margin - radius * 2, size - margin - radius * 2, size - margin, size - margin], fill=(76, 175, 80))
        draw.rectangle([margin + radius // 2, margin, size - margin - radius // 2, size - margin], fill=(76, 175, 80))
        draw.rectangle([margin, margin + radius // 2, size - margin, size - margin - radius // 2], fill=(76, 175, 80))

        # 绘制状态圆圈
        circle_margin = size // 5
        circle_size = size - 2 * circle_margin
        draw.ellipse([circle_margin, circle_margin, circle_margin + circle_size, circle_margin + circle_size],
                     fill=(76, 175, 80))

        # 绘制"日志"文字
        font_size = max(8, size // 4)
        try:
            font = ImageFont.truetype("arial.ttf", font_size)
        except:
            font = ImageFont.load_default()

        text = "LOG"
        # 获取文字边界框
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

        text_x = (size - text_width) // 2
        text_y = (size - text_height) // 2

        draw.text((text_x, text_y), text, fill=(255, 255, 255), font=font)

        images.append(img)

    # 保存为ICO
    images[0].save(output_path, format='ICO', sizes=[(img.width, img.height) for img in images])
    print(f"[OK] 已创建ICO文件: {output_path}")


def create_all_icons():
    """创建所有需要的图标文件"""
    project_root = Path(__file__).parent.parent
    icons_dir = project_root / 'resources' / 'icons'
    icons_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("PyLogMaster Agent - 图标生成工具")
    print("=" * 60)
    print()

    # 生成256x256的ICO文件（用于可执行文件）
    print("[INFO] 正在生成应用程序图标...")
    create_ico_file([16, 32, 48, 64, 128, 256], icons_dir / 'app_icon_256.ico')

    # 生成PNG格式的多尺寸图标（用于资源）
    print("[INFO] 正在生成PNG图标...")
    sizes = [16, 32, 48, 64, 128, 256]

    colors = {
        'normal': (76, 175, 80),    # 绿色 - 正常运行
        'stopped': (158, 158, 158), # 灰色 - 已停止
        'alert': (244, 67, 54),    # 红色 - 告警状态
        'warning': (255, 152, 0),  # 橙色 - 警告状态
    }

    for name, color in colors.items():
        for size in sizes:
            output_file = icons_dir / f'{name}_{size}x{size}.png'
            create_icon(size, color, output_file)

    # 生成通用的app_icon.png
    create_icon(256, colors['normal'], icons_dir / 'app_icon.png')

    print()
    print("=" * 60)
    print("[OK] 图标生成完成！")
    print("=" * 60)


if __name__ == '__main__':
    create_all_icons()
