# assets 素材目录

版式 JSON 里的 `image` 元素通过 `path` 指定本机绝对路径，图片放这里最省事：

```
assets/hero.jpg      主视觉
assets/detail.jpg    细节图
```

约定：

- 图片不入库（`.gitignore` 已排除），换成你自己的实拍图即可；
- 置入时会按 `w`/`h` 拉伸到目标尺寸，建议素材长宽比与目标框一致，避免变形；
- 支持 JPG/PNG/TIFF 等 CorelDRAW 可导入格式。
