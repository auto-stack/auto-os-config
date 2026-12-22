//! defaults — 内嵌的单文件模块默认模板(PLAN-020)。
//!
//! 空白安装的用户没有 `~/.config/autoos` 下的任何 `config.at`,旧实现在
//! 目标文件缺失时直接报读错误,设置应用对新用户完全不可用(OS-109 首败,
//! auto-os 债务 `OS109-CONFIG-FRESH-USER-NO-DEFAULTS`)。这里给五个基线
//! 单文件模块各留一份**只含合法根节点的空体**:缺文件时后端回落到它,
//! 消费方(桌面宿主等)对缺省值的既有解释因此不变,也不会带入个人路径、
//! 主题或供应商密钥。第三方 drop-in 模块没有模板,缺文件仍按原样报错。

/// 内嵌默认模板;未登记模板的模块返回 `None`。
pub fn default_source(id: &str) -> Option<&'static str> {
    match id {
        "desktop" => Some(include_str!("../defaults/desktop.at")),
        "autoterm" => Some(include_str!("../defaults/autoterm.at")),
        "ai-daemon" => Some(include_str!("../defaults/ai-daemon.at")),
        "ai-client" => Some(include_str!("../defaults/ai-client.at")),
        "auto-musk" => Some(include_str!("../defaults/auto-musk.at")),
        _ => None,
    }
}
