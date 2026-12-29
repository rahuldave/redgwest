// Offline reference for the port's update-check plumbing.
//
// `rref proxy < envs.jsonl`: each line a JSON object of environment variables (and `_DST`, the
// request URL, by default the GitHub releases URL). For each, the lines reqwest 0.13.5 logs and
// what its connector does for that request, using
// hyper-util 0.1.21's real `Matcher`, http 1.5's `Uri`, rustls-pki-types' `ServerName` and the
// system resolver (as hyper's `GaiResolver`).
//
// `rref url < cases.jsonl`: each line {"base": str, "loc_hex": hex} (a redirect) or
// {"next": str} (a pagination link). The target reqwest requests next, through tower-http
// 0.6.11's `resolve_uri`, reqwest's redirect policy and `IntoUrl`/`try_uri`, using url 2.5.8.
use std::io::BufRead;
use std::net::ToSocketAddrs;

const DST: &str = "https://api.github.com/repos/rahuldave/gest/releases?per_page=100";
const NAMES: &[&str] = &[
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy",
    "NO_PROXY", "no_proxy", "REQUEST_METHOD",
];

fn strip_brackets(h: &str) -> &str {
    h.strip_prefix('[').and_then(|h| h.strip_suffix(']')).unwrap_or(h)
}

fn proxy_case(env: &serde_json::Map<String, serde_json::Value>) -> serde_json::Value {
    for n in NAMES {
        std::env::remove_var(n);
    }
    let mut dst_s = DST.to_string();
    for (k, v) in env {
        if k == "_DST" {
            dst_s = v.as_str().unwrap().to_string();
            continue;
        }
        std::env::set_var(k, v.as_str().unwrap());
    }
    let m = hyper_util::client::proxy::matcher::Matcher::from_env();
    let dst: http::Uri = dst_s.parse().unwrap();
    let mut out = serde_json::Map::new();
    out.insert("start".into(), format!("starting new connection '{:?}'", dst.host()).into());
    let Some(i) = m.intercept(&dst) else {
        out.insert("decision".into(), "direct".into());
        return out.into();
    };
    out.insert("proxy".into(), format!("proxy({:?}) intercepts '{:?}'", i.uri(), dst.host()).into());
    let u = i.uri();
    let scheme = u.scheme_str().unwrap_or("");
    if scheme != "http" && scheme != "https" {
        out.insert("decision".into(), "fail_scheme".into());
        return out.into();
    }
    let host = u.host().unwrap_or("");
    let port = u.port_u16().unwrap_or(if u.scheme() == Some(&http::uri::Scheme::HTTPS) { 443 } else { 80 });
    if scheme == "https" {
        let mut h = host;
        if let Some(t) = h.strip_prefix('[').and_then(|x| x.strip_suffix(']')) {
            h = t;
        }
        if rustls_pki_types::ServerName::try_from(h.to_string()).is_err() {
            out.insert("decision".into(), "fail_name".into());
            return out.into();
        }
    }
    let bare = strip_brackets(host);
    let addrs: Vec<String> = if let Ok(a) = bare.parse::<std::net::Ipv4Addr>() {
        vec![std::net::SocketAddr::from((a, port)).to_string()]
    } else if let Ok(a) = bare.parse::<std::net::Ipv6Addr>() {
        vec![std::net::SocketAddr::from((a, port)).to_string()]
    } else if std::env::var_os("RREF_NO_DNS").is_some() {
        vec!["dns".to_string()]
    } else {
        match (bare, port).to_socket_addrs() {
            Ok(it) => it.map(|a| a.to_string()).collect(),
            Err(_) => vec![],
        }
    };
    out.insert("decision".into(), "connect".into());
    out.insert("scheme".into(), scheme.into());
    out.insert("host".into(), host.into());
    out.insert("port".into(), port.into());
    out.insert("addrs".into(), addrs.into());
    out.insert(
        "auth".into(),
        match i.basic_auth() {
            Some(v) => v.to_str().unwrap().to_string().into(),
            None => serde_json::Value::Null,
        },
    );
    out.into()
}

fn hex_decode(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

fn target(url: &url::Url) -> Result<http::Uri, String> {
    // `execute_request`: the scheme, then `try_uri`.
    if url.scheme() != "http" && url.scheme() != "https" {
        return Err("scheme".into());
    }
    url.as_str().parse::<http::Uri>().map_err(|_| "uri".to_string())
}

fn show(u: &http::Uri) -> serde_json::Value {
    let mut o = serde_json::Map::new();
    o.insert("ok".into(), u.to_string().into());
    o.insert("host".into(), u.host().unwrap_or("").into());
    o.insert("port".into(), u.port_u16().unwrap_or(if u.scheme() == Some(&http::uri::Scheme::HTTPS) { 443 } else { 80 }).into());
    o.into()
}

fn err(s: &str) -> serde_json::Value {
    let mut o = serde_json::Map::new();
    o.insert("err".into(), s.into());
    o.into()
}

fn url_case(c: &serde_json::Map<String, serde_json::Value>) -> serde_json::Value {
    if let Some(next) = c.get("next") {
        // `client.get(next)`: `IntoUrl` (parse, `has_host`), then `execute_request`.
        let Ok(u) = url::Url::parse(next.as_str().unwrap()) else { return err("parse") };
        if !u.has_host() {
            return err("nohost");
        }
        return match target(&u) {
            Ok(t) => show(&t),
            Err(e) => err(&e),
        };
    }
    let base: http::Uri = c["base"].as_str().unwrap().parse().unwrap();
    let bytes = hex_decode(c["loc_hex"].as_str().unwrap());
    let Ok(loc) = std::str::from_utf8(&bytes) else { return err("stop") };
    // tower-http's `resolve_uri`.
    let resolved = (|| {
        let base_url = url::Url::parse(&base.to_string()).ok()?;
        let r = base_url.join(loc).ok()?;
        http::Uri::try_from(String::from(r)).ok()
    })();
    let Some(location) = resolved else { return err("stop") };
    // `TowerRedirectPolicy::redirect`.
    let Ok(next_url) = url::Url::parse(&location.to_string()) else { return err("builder") };
    if next_url.scheme() != "http" && next_url.scheme() != "https" {
        return err("scheme");
    }
    show(&location)
}

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let stdin = std::io::stdin();
    for line in stdin.lock().lines() {
        let line = line.unwrap();
        let v: serde_json::Value = serde_json::from_str(&line).unwrap();
        let o = v.as_object().unwrap();
        let r = if mode == "proxy" { proxy_case(o) } else { url_case(o) };
        println!("{}", r);
    }
}
