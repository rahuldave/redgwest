use pulldown_cmark::{Event, Options, Parser, Tag, TagEnd, CodeBlockKind, LinkType, BlockQuoteKind, Alignment, MetadataBlockKind};
use std::io::Read;

fn esc(s: &str) -> String {
    let mut o = String::new();
    for c in s.chars() {
        match c {
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            '|' => o.push_str("\\p"),
            _ => o.push(c),
        }
    }
    o
}
fn lt(t: LinkType) -> String {
    match t {
        LinkType::Inline => "inline".into(),
        LinkType::Reference => "reference".into(),
        LinkType::ReferenceUnknown => "reference_unknown".into(),
        LinkType::Collapsed => "collapsed".into(),
        LinkType::CollapsedUnknown => "collapsed_unknown".into(),
        LinkType::Shortcut => "shortcut".into(),
        LinkType::ShortcutUnknown => "shortcut_unknown".into(),
        LinkType::Autolink => "autolink".into(),
        LinkType::Email => "email".into(),
        LinkType::WikiLink { has_pothole } => format!("wiki{}", has_pothole as u8),
    }
}
fn bq(k: Option<BlockQuoteKind>) -> &'static str {
    match k { None => "-", Some(BlockQuoteKind::Note) => "note", Some(BlockQuoteKind::Tip) => "tip", Some(BlockQuoteKind::Important) => "important", Some(BlockQuoteKind::Warning) => "warning", Some(BlockQuoteKind::Caution) => "caution" }
}
fn mk(k: MetadataBlockKind) -> &'static str { match k { MetadataBlockKind::YamlStyle => "yaml", MetadataBlockKind::PlusesStyle => "plus" } }
fn tag(t: &Tag) -> String {
    match t {
        Tag::Paragraph => "p".into(),
        Tag::Heading { level, id, classes, attrs } => {
            let mut s = format!("h{}", *level as u8);
            if let Some(id) = id { s.push_str(&format!(" #{}", esc(id))); }
            for c in classes { s.push_str(&format!(" .{}", esc(c))); }
            for (k, v) in attrs { s.push_str(&format!(" {}={}", esc(k), v.as_ref().map(|v| esc(v)).unwrap_or("~".into()))); }
            s
        }
        Tag::BlockQuote(k) => format!("quote {}", bq(*k)),
        Tag::CodeBlock(CodeBlockKind::Indented) => "code indented".into(),
        Tag::CodeBlock(CodeBlockKind::Fenced(i)) => format!("code fenced {}", esc(i)),
        Tag::HtmlBlock => "htmlblock".into(),
        Tag::List(s) => format!("list {}", s.map(|n| n.to_string()).unwrap_or("-".into())),
        Tag::Item => "item".into(),
        Tag::FootnoteDefinition(l) => format!("footdef {}", esc(l)),
        Tag::DefinitionList => "dl".into(),
        Tag::DefinitionListTitle => "dt".into(),
        Tag::DefinitionListDefinition => "dd".into(),
        Tag::Table(a) => format!("table {}", a.iter().map(|x| match x { Alignment::None => "n", Alignment::Left => "l", Alignment::Center => "c", Alignment::Right => "r" }).collect::<Vec<_>>().join("")),
        Tag::TableHead => "thead".into(),
        Tag::TableRow => "tr".into(),
        Tag::TableCell => "td".into(),
        Tag::Emphasis => "em".into(),
        Tag::Strong => "strong".into(),
        Tag::Strikethrough => "del".into(),
        Tag::Superscript => "sup".into(),
        Tag::Subscript => "sub".into(),
        Tag::Link { link_type, dest_url, title, id } => format!("a {} {} {} {}", lt(*link_type), esc(dest_url), esc(title), esc(id)),
        Tag::Image { link_type, dest_url, title, id } => format!("img {} {} {} {}", lt(*link_type), esc(dest_url), esc(title), esc(id)),
        Tag::MetadataBlock(k) => format!("meta {}", mk(*k)),
    }
}
fn tagend(t: &TagEnd) -> String {
    match t {
        TagEnd::Paragraph => "p".into(),
        TagEnd::Heading(l) => format!("h{}", *l as u8),
        TagEnd::BlockQuote(k) => format!("quote {}", bq(*k)),
        TagEnd::CodeBlock => "code".into(),
        TagEnd::HtmlBlock => "htmlblock".into(),
        TagEnd::List(o) => format!("list {}", *o as u8),
        TagEnd::Item => "item".into(),
        TagEnd::FootnoteDefinition => "footdef".into(),
        TagEnd::DefinitionList => "dl".into(),
        TagEnd::DefinitionListTitle => "dt".into(),
        TagEnd::DefinitionListDefinition => "dd".into(),
        TagEnd::Table => "table".into(),
        TagEnd::TableHead => "thead".into(),
        TagEnd::TableRow => "tr".into(),
        TagEnd::TableCell => "td".into(),
        TagEnd::Emphasis => "em".into(),
        TagEnd::Strong => "strong".into(),
        TagEnd::Strikethrough => "del".into(),
        TagEnd::Superscript => "sup".into(),
        TagEnd::Subscript => "sub".into(),
        TagEnd::Link => "a".into(),
        TagEnd::Image => "img".into(),
        TagEnd::MetadataBlock(k) => format!("meta {}", mk(*k)),
    }
}
fn dump(input: &str, options: Options) -> String {
    let mut out = Vec::new();
    for ev in Parser::new_ext(input, options) {
        out.push(match ev {
            Event::Start(t) => format!("S {}", tag(&t)),
            Event::End(t) => format!("E {}", tagend(&t)),
            Event::Text(s) => format!("T {}", esc(&s)),
            Event::Code(s) => format!("C {}", esc(&s)),
            Event::InlineMath(s) => format!("M {}", esc(&s)),
            Event::DisplayMath(s) => format!("D {}", esc(&s)),
            Event::Html(s) => format!("H {}", esc(&s)),
            Event::InlineHtml(s) => format!("I {}", esc(&s)),
            Event::FootnoteReference(s) => format!("F {}", esc(&s)),
            Event::SoftBreak => "soft".into(),
            Event::HardBreak => "hard".into(),
            Event::Rule => "rule".into(),
            Event::TaskListMarker(b) => format!("task {}", b as u8),
        });
    }
    out.join("|")
}
// Each record is `MODE OPTIONS\u{1}INPUT`: MODE `e` writes the events, `h` the HTML of
// `html::push_html`; OPTIONS is the `Options` bits in decimal.
fn main() {
    let mut buf = String::new();
    std::io::stdin().read_to_string(&mut buf).unwrap();
    let mut first = true;
    for rec in buf.split('\u{0}') {
        if !first { print!("\u{0}"); }
        first = false;
        let (head, input) = rec.split_once('\u{1}').unwrap();
        let (mode, bits) = head.split_once(' ').unwrap();
        let options = Options::from_bits_truncate(bits.parse().unwrap());
        if mode == "h" {
            let mut s = String::new();
            pulldown_cmark::html::push_html(&mut s, Parser::new_ext(input, options));
            print!("{}", s);
        } else {
            print!("{}", dump(input, options));
        }
    }
}
