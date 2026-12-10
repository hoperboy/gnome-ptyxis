# gnome-ptyxis

Ptyxis 的垂直标签栏补丁：标签可以排在窗口左侧或右侧，每个标签一行，标题横排。

本仓库只保存补丁，不包含上游源码。

- 上游：<https://gitlab.gnome.org/chergert/ptyxis>
- 基线：tag `50.1`（`0f045a6`）

## 补丁

| 补丁 | 改动文件 | 说明 |
|------|----------|------|
| `0001-window-add-an-optional-vertical-tab-list-tab-bar-pos.patch` | `src/` 下 12 个文件（其中 `ptyxis-tab-sidebar.c`、`ptyxis-tab-sidebar.h` 是新增的）、`po/POTFILES.in` | 新增设置项 `tab-bar-position`（`top` / `left` / `right`，默认 `top`）。设为 `left` 或 `right` 时，标签列在终端旁边的侧栏里，代替顶部的横向标签栏 |

侧栏的行为：

- 单击切换标签，中键遵循 `tab-middle-click` 设置，右键或长按打开标签菜单；每行有关闭按钮，固定的标签显示图钉。
- 标题过长时省略，悬停显示全文。
- 只有一个标签时不显示；全屏时改用自动隐藏的标签栏。这两点和原来的标签栏一致。
- 侧栏宽度固定，不能在侧栏里拖拽排序（标签总览里仍然可以）。

## 使用

```sh
git clone --depth 1 --branch 50.1 https://gitlab.gnome.org/chergert/ptyxis.git
cd ptyxis
git am /path/to/gnome-ptyxis/patches/*.patch
```

编译安装打过补丁的版本后，切换标签栏位置：

```sh
gsettings set org.gnome.Ptyxis tab-bar-position left
```

可选值：`left`、`right`、`top`。也可以在首选项里改：Behavior → Interface → Tab Bar Position。

## 许可

补丁是 Ptyxis 的衍生作品，和上游一样采用 GPL-3.0-or-later。
