"""Static social links shared by the offline guide and all report modes."""

from __future__ import annotations

from html import escape

from scripts.report_i18n import SUPPORTED_LANGS, tr


# Simple Icons 16.42.0. Keep each 24 × 24 path exactly as published.
_TIKTOK = (
    'M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1'
    '.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.'
    '94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03'
    '-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.'
    '32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1'
    '.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z'
)
_XIAOHONGSHU = (
    'M22.405 9.879c.002.016.01.02.07.019h.725a.797.797 0 0 0 .78-.972.794.794 0 0 0-.884-.618.795.795 0 0'
    ' 0-.692.794c0 .101-.002.666.001.777zm-11.509 4.808c-.203.001-1.353.004-1.685.003a2.528 2.528 0 0 1-.'
    '766-.126.025.025 0 0 0-.03.014L7.7 16.127a.025.025 0 0 0 .01.032c.111.06.336.124.495.124.66.01 1.32.'
    '002 1.981 0 .01 0 .02-.006.023-.015l.712-1.545a.025.025 0 0 0-.024-.036zM.477 9.91c-.071 0-.076.002-'
    '.076.01a.834.834 0 0 0-.01.08c-.027.397-.038.495-.234 3.06-.012.24-.034.389-.135.607-.026.057-.033.0'
    '42.003.112.046.092.681 1.523.787 1.74.008.015.011.02.017.02.008 0 .033-.026.047-.044.147-.187.268-.3'
    '91.371-.606.306-.635.44-1.325.486-1.706.014-.11.021-.22.03-.33l.204-2.616.022-.293c.003-.029 0-.033-'
    '.03-.034zm7.203 3.757a1.427 1.427 0 0 1-.135-.607c-.004-.084-.031-.39-.235-3.06a.443.443 0 0 0-.01-.'
    '082c-.004-.011-.052-.008-.076-.008h-1.48c-.03.001-.034.005-.03.034l.021.293c.076.982.153 1.964.233 2'
    '.946.05.4.186 1.085.487 1.706.103.215.223.419.37.606.015.018.037.051.048.049.02-.003.742-1.642.804-1'
    '.765.036-.07.03-.055.003-.112zm3.861-.913h-.872a.126.126 0 0 1-.116-.178l1.178-2.625a.025.025 0 0 0-'
    '.023-.035l-1.318-.003a.148.148 0 0 1-.135-.21l.876-1.954a.025.025 0 0 0-.023-.035h-1.56c-.01 0-.02.0'
    '06-.024.015l-.926 2.068c-.085.169-.314.634-.399.938a.534.534 0 0 0-.02.191.46.46 0 0 0 .23.378.981.9'
    '81 0 0 0 .46.119h.59c.041 0-.688 1.482-.834 1.972a.53.53 0 0 0-.023.172.465.465 0 0 0 .23.398c.15.09'
    '2.342.12.475.12l1.66-.001c.01 0 .02-.006.023-.015l.575-1.28a.025.025 0 0 0-.024-.035zm-6.93-4.937H3.'
    '1a.032.032 0 0 0-.034.033c0 1.048-.01 2.795-.01 6.829 0 .288-.269.262-.28.262h-.74c-.04.001-.044.004'
    '-.04.047.001.037.465 1.064.555 1.263.01.02.03.033.051.033.157.003.767.009.938-.014.153-.02.3-.06.438'
    '-.132.3-.156.49-.419.595-.765.052-.172.075-.353.075-.533.002-2.33 0-4.66-.007-6.991a.032.032 0 0 0-.'
    '032-.032zm11.784 6.896c0-.014-.01-.021-.024-.022h-1.465c-.048-.001-.049-.002-.05-.049v-4.66c0-.072-.'
    '005-.07.07-.07h.863c.08 0 .075.004.075-.074V8.393c0-.082.006-.076-.08-.076h-3.5c-.064 0-.075-.006-.0'
    '75.073v1.445c0 .083-.006.077.08.077h.854c.075 0 .07-.004.07.07v4.624c0 .095.008.084-.085.084-.37 0-1'
    '.11-.002-1.304 0-.048.001-.06.03-.06.03l-.697 1.519s-.014.025-.008.036c.006.01.013.008.058.008 1.748'
    '.003 3.495.002 5.243.002.03-.001.034-.006.035-.033v-1.539zm4.177-3.43c0 .013-.007.023-.02.024-.346.0'
    '06-.692.004-1.037.004-.014-.002-.022-.01-.022-.024-.005-.434-.007-.869-.01-1.303 0-.072-.006-.071.07'
    '-.07l.733-.003c.041 0 .081.002.12.015.093.025.16.107.165.204.006.431.002 1.153.001 1.153zm2.67.244a1'
    '.953 1.953 0 0 0-.883-.222h-.18c-.04-.001-.04-.003-.042-.04V10.21c0-.132-.007-.263-.025-.394a1.823 1'
    '.823 0 0 0-.153-.53 1.533 1.533 0 0 0-.677-.71 2.167 2.167 0 0 0-1-.258c-.153-.003-.567 0-.72 0-.07 '
    '0-.068.004-.068-.065V7.76c0-.031-.01-.041-.046-.039H17.93s-.016 0-.023.007c-.006.006-.008.012-.008.0'
    '23v.546c-.008.036-.057.015-.082.022h-.95c-.022.002-.028.008-.03.032v1.481c0 .09-.004.082.082.082h.91'
    '3c.082 0 .072.128.072.128V11.19s.003.117-.06.117h-1.482c-.068 0-.06.082-.06.082v1.445s-.01.068.064.0'
    '68h1.457c.082 0 .076-.006.076.079v3.225c0 .088-.007.081.082.081h1.43c.09 0 .082.007.082-.08v-3.27c0-'
    '.029.006-.035.033-.035l2.323-.003c.098 0 .191.02.28.061a.46.46 0 0 1 .274.407c.008.395.003.79.003 1.'
    '185 0 .259-.107.367-.33.367h-1.218c-.023.002-.029.008-.028.033.184.437.374.871.57 1.303a.045.045 0 0'
    ' 0 .04.026c.17.005.34.002.51.003.15-.002.517.004.666-.01a2.03 2.03 0 0 0 .408-.075c.59-.18.975-.698.'
    '976-1.313v-1.981c0-.128-.01-.254-.034-.38 0 .078-.029-.641-.724-.998z'
)
_BILIBILI = (
    'M17.813 4.653h.854c1.51.054 2.769.578 3.773 1.574 1.004.995 1.524 2.249 1.56 3.76v7.36c-.036 1.51-.5'
    '56 2.769-1.56 3.773s-2.262 1.524-3.773 1.56H5.333c-1.51-.036-2.769-.556-3.773-1.56S.036 18.858 0 17.'
    '347v-7.36c.036-1.511.556-2.765 1.56-3.76 1.004-.996 2.262-1.52 3.773-1.574h.774l-1.174-1.12a1.234 1.'
    '234 0 0 1-.373-.906c0-.356.124-.658.373-.907l.027-.027c.267-.249.573-.373.92-.373.347 0 .653.124.92.'
    '373L9.653 4.44c.071.071.134.142.187.213h4.267a.836.836 0 0 1 .16-.213l2.853-2.747c.267-.249.573-.373'
    '.92-.373.347 0 .662.151.929.4.267.249.391.551.391.907 0 .355-.124.657-.373.906zM5.333 7.24c-.746.018'
    '-1.373.276-1.88.773-.506.498-.769 1.13-.786 1.894v7.52c.017.764.28 1.395.786 1.893.507.498 1.134.756'
    ' 1.88.773h13.334c.746-.017 1.373-.275 1.88-.773.506-.498.769-1.129.786-1.893v-7.52c-.017-.765-.28-1.'
    '396-.786-1.894-.507-.497-1.134-.755-1.88-.773zM8 11.107c.373 0 .684.124.933.373.25.249.383.569.4.96v'
    '1.173c-.017.391-.15.711-.4.96-.249.25-.56.374-.933.374s-.684-.125-.933-.374c-.25-.249-.383-.569-.4-.'
    '96V12.44c0-.373.129-.689.386-.947.258-.257.574-.386.947-.386zm8 0c.373 0 .684.124.933.373.25.249.383'
    '.569.4.96v1.173c-.017.391-.15.711-.4.96-.249.25-.56.374-.933.374s-.684-.125-.933-.374c-.25-.249-.383'
    '-.569-.4-.96V12.44c.017-.391.15-.711.4-.96.249-.249.56-.373.933-.373Z'
)

# Only these fixed destinations may navigate off-page. The three Douyin
# layers use the same path, with the two accent colours offset in CSS.
_LINKS = (
    ("douyin", "https://v.douyin.com/qH25jNK0HKI/", "0 0 24 24", f'<path d="{_TIKTOK}"/>' * 3),
    ("xiaohongshu", "https://xhslink.cn/o/6Ish4od7oTT", "0 0 24 24", f'<path d="{_XIAOHONGSHU}"/>'),
    ("bilibili", "https://b23.tv/fo5fN1e", "0 0 24 24", f'<path d="{_BILIBILI}"/>'),
    # Arcticons xianyu: crop the outer padding and paint the original rect behind the lettering.
    ("xianyu", "https://m.tb.cn/h.jBC700f?tk=hkoY6IOUwZl", "4 4 40 40",
     '<rect width="37" height="37" x="5.5" y="5.5" rx="4" ry="4"/>'
     '<path d="M12.286 17.303h.152m-.211 4.646h6.787m-3.394-2.154v10.903m2.9-5.752v5.752m-5.8-5.752v5.752M'
     '9.726 17.302v13.355m5.424-13.355h5.363c.554 0 1 .446 1 1v12.355m4.197-.194c1.362-.866 3.917-.994 6.4'
     '57-.208c2.15.666 4.355.331 6.107-.503M31.8 20.768v6.272m-6.05-3.136h12.1m-11.1-3.136h10.1c.553 0 1 .'
     '446 1 1v4.271c0 .554-.447 1-1 1h-10.1c-.554 0-1-.446-1-1v-4.27c0-.555.446-1 1-1zm-1-2.111v-.355c0-.5'
     '54.446-1 1-1h10.1c.553 0 1 .446 1 1v.355"/>'),
)


def render_about(lang: str | None = None) -> str:
    """Reports have a fixed language. The guide switches via the root lang attribute."""
    def label(key: str) -> str:
        if lang is not None:
            return escape(tr(lang, "html.about." + key))
        return "".join(
            f'<span lang="{code}">{escape(tr(code, "html.about." + key))}</span>'
            for code in SUPPORTED_LANGS
        )

    links = "\n".join(
        f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
        f'<svg class="about-{key}" viewBox="{viewbox}" aria-hidden="true">{icon}</svg>{label(key)}</a>'
        for key, url, viewbox, icon in _LINKS
    )
    return (
        '<section class="nikki-about" aria-labelledby="nikki-about-title">\n'
        f'<div class="nikki-about-head"><h2 id="nikki-about-title">{label("title")}</h2>'
        f'<span>{label("new_tab")}</span></div>\n'
        f'<div class="nikki-about-links">\n{links}\n</div>\n</section>'
    )


CSS = """
.nikki-about{--about-accent:var(--accent,#8e3d5b);--about-edge:var(--edge,#ebdfe0);--about-hover:#fff0f1;
max-width:1160px;margin:18px auto 0;color:var(--ink,#342635)}
#mode-professional:checked~.nikki-about{--about-accent:var(--brand);--about-edge:var(--line);
--about-hover:#eaf4ff;color:var(--fg)}
.nikki-about-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.nikki-about h2{margin:0;font-size:16px;line-height:1.4;color:var(--about-accent)}
.nikki-about-head>span{font-size:13px;color:var(--quiet,var(--muted))}
.nikki-about-links{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.nikki-about a{display:flex;align-items:center;justify-content:center;gap:10px;padding:11px 6px;min-height:44px;
border:1px solid var(--about-edge);border-radius:12px;background:var(--paper,#fff);color:inherit;
text-decoration:none;font-size:14px;font-weight:600;line-height:1.4;overflow-wrap:anywhere}
/* Keep the silhouettes equal and give the wide wordmarks more room inside. */
.nikki-about svg{flex:none;box-sizing:border-box;width:26px;height:26px;padding:3px;border-radius:6px;
fill:#fff;stroke:none;forced-color-adjust:none}
.nikki-about .about-douyin{background:#162238}
.nikki-about .about-douyin path:first-child{fill:#25f4ee;transform:translate(-.55px,-.35px)}
.nikki-about .about-douyin path:nth-child(2){fill:#fe2c55;transform:translate(.55px,.35px)}
.nikki-about .about-xiaohongshu{background:#ff2442;padding:1.5px}
.nikki-about .about-bilibili{background:#fb7299}
.nikki-about .about-xianyu{background:#ffe100;fill:#ffe100;padding:0}
.nikki-about .about-xianyu path{fill:none;stroke:#171717;stroke-width:2.1;stroke-linecap:round;stroke-linejoin:round}
html:lang(en) .nikki-about [lang="zh-CN"],html:lang(zh) .nikki-about [lang="en"]{display:none}
@media(hover:hover) and (pointer:fine){
.nikki-about a:hover{border-color:var(--about-accent);color:var(--about-accent);background:var(--about-hover)}
}
.nikki-about a:focus-visible,.nikki-about a:active{border-color:var(--about-accent);background:var(--about-hover)}
@media(max-width:760px){
.nikki-about-links{gap:8px}
.nikki-about a{gap:8px;padding-inline:4px}
}
@media(max-width:600px){
.nikki-about-links{grid-template-columns:repeat(2,minmax(0,1fr))}
/* Center a shared icon and label area so short names don't move the icon. */
.nikki-about a{justify-content:flex-start;padding-block:9px;padding-inline-start:max(4px,calc(50% - 38px))}
html:lang(en) .nikki-about a{padding-inline-start:max(4px,calc(50% - 62px))}
.nikki-about svg{width:24px;height:24px}
}
@media print{.nikki-about{display:none}}

/*! Icon credits for this standalone document. Brand artwork, names and marks belong to their owners.
The Simple Icons 16.42.0 library is distributed under CC0 1.0. Icons used: tiktok, xiaohongshu, bilibili.
https://github.com/simple-icons/simple-icons/tree/16.42.0/icons
Original paths on brand-coloured backgrounds. Douyin layering inspired by Meow Star Map.

Arcticons by Donnnno and contributors, via @iconify-json/arcticons 1.2.64
https://github.com/Arcticons-Team/Arcticons
xianyu: cropped padding, reordered shapes, adjusted colours and stroke width.
This icon remains licensed under CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/
*/
"""
