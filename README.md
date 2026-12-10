# gnome-ptyxis

Ptyxis 的垂直标签栏补丁：标签可以排在窗口左侧或右侧，每个标签一行，标题横排。

本仓库保存补丁、用它做的 Flatpak 构建和测试脚本，不包含上游源码。

- 上游：<https://gitlab.gnome.org/chergert/ptyxis>
- 基线：tag `50.1`（`0f045a6`）

![标签栏在左侧](build/ptyxis-vtabs/left-tabs-test.png)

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

## Flatpak 构建

`build/ptyxis-vtabs/` 是打过补丁的 50.1 的 Flatpak 构建。应用 ID 是 `app.devsuite.Ptyxis.VTabs`（菜单里叫 “Ptyxis VTabs”），可以和 Flathub 的原版 Ptyxis 同时安装，各用各的设置。

| 文件 | 说明 |
|------|------|
| `ptyxis-vtabs-50.1.flatpak` | 单文件安装包（x86_64），需要运行时 `org.gnome.Platform//51` |
| `install.sh` | 把安装包装到当前用户，并设置标签栏位置 |
| `build.sh`、`app.devsuite.Ptyxis.VTabs.json`、`vertical-tabs.patch` | 构建脚本、manifest 和构建用的补丁（改动与 `patches/` 里的相同，只是不带提交信息） |
| `build-deps-installed.txt` | 构建和安装对构建机做的改动，以及撤销方法 |
| `left-tabs-test.png` | 上面的截图 |

安装，标签栏默认放在左侧（参数可以是 `left`、`right`、`top`）：

```sh
build/ptyxis-vtabs/install.sh
```

第一次安装时会把原版 Ptyxis 的设置复制过来。之后切换标签栏位置：

```sh
flatpak run --command=gsettings app.devsuite.Ptyxis.VTabs set org.gnome.Ptyxis tab-bar-position right
```

卸载：

```sh
flatpak uninstall --user app.devsuite.Ptyxis.VTabs
flatpak override --user --reset app.devsuite.Ptyxis.VTabs
rm -rf ~/.var/app/app.devsuite.Ptyxis.VTabs
```

重新构建需要 `flatpak-builder`，以及 `org.gnome.Platform//51` 和 `org.gnome.Sdk//51`。`build.sh` 用上游的 50.1 发布包加 `vertical-tabs.patch` 构建，并重新生成安装包；再用 `install.sh` 从安装包安装：

```sh
build/ptyxis-vtabs/build.sh
build/ptyxis-vtabs/install.sh
```

补丁在仓库里有两份。改了源码之后，`build.sh --refresh` 只重新生成 `vertical-tabs.patch`，`patches/` 里的那份要另外用 `git format-patch 50.1` 重新生成。

### 已知问题

没有 GPU 渲染节点的机器（`/dev/dri` 下没有 `renderD*`）上，GTK 会用 Mesa 的软件 Vulkan（lavapipe）渲染。构建机就是这样，补丁版在它的桌面上崩溃过两次，崩溃点都在这个驱动里（内核日志：`segfault … in libvulkan_lvp.so`）。

`install.sh` 在这样的机器上会给这个应用加上 `GSK_RENDERER=cairo`，改用 cairo 渲染。这是规避，不是修复：触发条件没有查清，在测试环境（Xvfb）里走同一条渲染路径也没能复现；改用 cairo 之后在真实桌面上是否稳定，也还没有验证。撤销：

```sh
flatpak override --user --unset-env=GSK_RENDERER app.devsuite.Ptyxis.VTabs
```

## 测试

`tests/` 里的脚本在私有的 Xvfb 显示上操作安装好的 Flatpak 应用，不碰当前桌面；改动的设置在结束时恢复。

| 脚本 | 说明 |
|------|------|
| `e2e_vtabs.py` | 验收测试，14 项检查：用 OCR 在截图里找标签标题，用真实的鼠标、键盘事件操作，再用窗口标题和 AT-SPI 核对 |
| `smoke_ui.sh`、`prefs_check.py` | 验收测试没有操作到的部分：首选项里的那一行、标签总览、干净退出 |
| `noise_probe.py` | 分阶段操作标签栏和侧栏，列出应用日志里的 GTK 警告；在未打补丁的构建上跑，可以知道哪些警告与补丁无关 |
| `xsession.sh` | 测试用的 X 会话；`VTABS_RENDERER` 指定渲染器（默认 `cairo`） |
| `isolated.sh` | 把命令放进独立的会话里跑（私有的 D-Bus 会话总线、HOME 和显示），应用正在使用时也能测 |
| `atspi_dump.py` | 调试用，打印应用的无障碍树 |

```sh
tests/isolated.sh tests/e2e_vtabs.py
```

不经过 `isolated.sh` 直接运行时，如果应用正开着，测试会拒绝执行，不会去动正在用的终端。

依赖：`Xvfb`、`xdotool`、`xauth`、`xdpyinfo`、ImageMagick（`import`、`convert`）、`tesseract`、`dbus-run-session`，以及带 AT-SPI 绑定的 PyGObject；装了 `xfwm4` 时用它做窗口管理器。

## 许可

补丁是 Ptyxis 的衍生作品，和上游一样采用 GPL-3.0-or-later。安装包是打过补丁的 Ptyxis 及其依赖的二进制，各自沿用上游的许可；对应的源码是 manifest 里列出的上游源码加本仓库的补丁。仓库里的其他文件（脚本、测试）按 `LICENSE`（Apache-2.0）。
