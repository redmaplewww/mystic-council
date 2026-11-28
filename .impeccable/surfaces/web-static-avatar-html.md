---
version: 1
slug: "web-static-avatar-html"
primary_target: "web/static/avatar.html"
related_targets: ["web/static/avatar-theme.css","web/static/avatar.js"]
---

# 赛博分身

Primary target: web/static/avatar.html
Related targets: web/static/avatar-theme.css, web/static/avatar.js
Visitor mode: Operate

用户于 2026-11-17 委托视觉方向并要求重做视觉与操作布局，于 2026-11-19 明确要求玄幻、算命氛围及简单的人生轨迹动画。沿用当前产品功能与原生前端技术栈，界面直接从代码实现。用户主要在桌面阅读和比较个人选择，手机用于补充资料与重访结果；玄墨与深青内容区承载长文本，古金行动、宋体标题和细线命盘建立观星问命的氛围。

当前方向为“观星问命”。保留个人路径地图册中已经实现的信息对齐、正文阅读尺度、行动指向、选中状态、主支线区分与渐进披露原则；视觉真相以当前 `avatar-theme.css`、`avatar.js` 和根目录 `DESIGN.md` 为准。

## Direction contract

THESIS: 用户于 2026-11-19 要求玄幻与算命的氛围，并为人生轨迹增加简单动画。观星问命将命盘刻线与实际年份星轨结合，先看吉凶，再沿本人所选道路查看发展。

OWN-WORLD: 玄墨 #0c1519、深青面板 #131f23、古金 #d4b77b、玉青 #99c4b4 与月白 #ede6d6。宋体标题与无衬线正文分工，命盘采用细线几何，按钮、表单和导航使用熟悉的操作方式。

STORY: 建立画像，提出眼前选择，先看各条道路的吉凶、机会与风险，由本人选定一条道路和 3–5 年时长，再让分身按本人的人格逐年行动，查看连续的生活发展。既有分支历史使用路径图，新会话使用年度经历记录。

FIRST VIEWPORT: 左侧 232px 玄墨导航，顶部面包屑。左侧为问事表单，右侧金线命盘和三步流程。人生轨迹在年度经历上方提供一条按真实年份排列的星轨，光点在约八秒内逐年前进，同步显示当年事件并高亮对应年份。可暂停、重播、手选年份并跳转到年度正文。手机保留完整年份与单列正文。

FORM: 七个文化参考依次为敦煌星图、玄幻片头、古籍占辞、青瓷釉色、水墨山海、武侠竹简、观星台。采用第七项的夜色、金线和行运星轨，seed:4e9ae53555b3d0d6。用户已委托具体方向，本轮按明确的玄幻要求直接实现。动画使用 SVG 路径与 Web Animations API，无新增运行库。减少动态效果时静态显示整条路径，年份选择继续可用。

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
