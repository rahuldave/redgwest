#!/usr/bin/env python3
"""Linux CA store loading, the port against the oracle (review findings 3 and 4 of round 9).

    ca_fuzz.py PORT_BINARY [ORACLE_BINARY] [SEEDS] [CASES]

reqwest's rustls verifier reads the system's CA certificates as gest builds an HTTP client, and
logs what it found (rustls-native-certs 0.8.5, the rustls-pki-types 1.16.0 PEM reader, webpki's
trust anchor parse, rustls-platform-verifier 0.7.1). Each case builds a store, runs
`gest -vv version` with both binaries inside `unshare -rmn` (no network), and compares the stderr
lines about CA certificates. A store is either a tmpfs mounted over /etc/ssl (the probed paths of
openssl-probe), or a temporary tree named by SSL_CERT_FILE and SSL_CERT_DIR.

First the named cases of the review: a dangling link at a probed path, one unreadable file behind
two links, a Latin-1 comment, indented BEGIN and END lines, a certificate webpki refuses, and a
v1 certificate; and, for webpki's DER lengths, an element of 127 bytes with its length in the
long form (refused) and in the short form, and one of 128 bytes in the long form. Then CASES random stores (default 40) for each seed of 1..SEEDS (default 3):
PEM files with mixed line ends, broken markers, bad base64 and unknown sections; certificates
from the system store, mutated as DER trees or bytes; links, hard links, dangling links, links to
an unreadable file (/etc/shadow) and to directories.

Prints each difference and exits 1 when there is one. Exits 2 when it cannot run: not Linux, or
`unshare -rmn` refused.
"""
import base64, os, platform, random, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if len(sys.argv) < 2:
    sys.exit(__doc__)
PORT = os.path.abspath(sys.argv[1])
ORACLE = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', '..', 'oracle', 'gest-rust'))
SEEDS = int(sys.argv[3]) if len(sys.argv) > 3 else 3
CASES = int(sys.argv[4]) if len(sys.argv) > 4 else 40
if platform.system() != 'Linux':
    print('ca_fuzz.py: does not apply: the CA store is read this way on Linux only')
    sys.exit(2)
if subprocess.run(['unshare', '-rmn', 'true'], capture_output=True).returncode != 0:
    print('ca_fuzz.py: cannot run: `unshare -rmn` is refused (user namespaces off?)')
    sys.exit(2)
rng = random.Random(0)
def real_certs():
    out, cur = [], None
    for line in open('/etc/ssl/certs/ca-certificates.crt'):
        if line.startswith('-----BEGIN CERTIFICATE'):
            cur = []
        elif line.startswith('-----END CERTIFICATE'):
            out.append(base64.b64decode(''.join(cur)))
            cur = None
        elif cur is not None:
            cur.append(line.strip())
    return out
REAL = real_certs()

# --- DER tree -------------------------------------------------------------------------------
def enc_len(n):
    if n < 128: return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([0x80 | len(b)]) + b
def parse(b):
    items, i = [], 0
    while i < len(b):
        tag = b[i]; l = b[i + 1]; i += 2
        if l & 0x80:
            k = l & 0x7f; l = int.from_bytes(b[i:i + k], 'big'); i += k
        v = b[i:i + l]; i += l
        items.append([tag, parse(v) if tag & 0x20 else v])
    return items
def enc(items):
    out = b''
    for tag, v in items:
        if tag is None:
            # Bytes written as they are (an element with a length in a form `enc_len` never writes).
            out += v
            continue
        body = enc(v) if isinstance(v, list) else v
        out += bytes([tag]) + enc_len(len(body)) + body
    return out
def nodes(items, acc):
    for it in items:
        acc.append((items, it))
        if isinstance(it[1], list): nodes(it[1], acc)
    return acc

def mutate_tree(der):
    t = parse(der)
    for _ in range(rng.randint(1, 2)):
        acc = nodes(t, [])
        if not acc:
            break
        parent, it = rng.choice(acc)
        m = rng.randrange(8)
        if m == 0 and len(parent) > 0: parent.remove(it)
        elif m == 1: parent.insert(parent.index(it), [it[0], it[1] if not isinstance(it[1], list) else list(it[1])])
        elif m == 2: it[0] = rng.choice([0x30, 0x31, 0x02, 0x03, 0x04, 0x05, 0x06, 0x01, 0xa0, 0xa3, 0xa1, 0x80])
        elif m == 3 and not isinstance(it[1], list): it[1] = bytes([rng.randrange(256)]) * rng.randint(0, 3)
        elif m == 4 and not isinstance(it[1], list) and len(it[1]) > 0: it[1] = it[1][:-1]
        elif m == 5: parent.append([0x02, b'\x01'])
        elif m == 6 and it[0] == 0x01: it[1] = rng.choice([b'\xff', b'\x00', b'\x01', b'\xff\xff', b''])
        elif m == 7 and isinstance(it[1], list): it[1] = []
    return enc(t)

def v1_of(der):
    t = parse(der)
    tbs = t[0][1][0][1]
    if tbs and tbs[0][0] == 0xa0: del tbs[0]
    if tbs and tbs[-1][0] == 0xa3: del tbs[-1]
    return enc(t)

def raw_mutate(der):
    b = bytearray(der)
    m = rng.randrange(4)
    if m == 0:
        i = rng.randrange(len(b)); b[i] = rng.randrange(256)
    elif m == 1: b = b[:rng.randrange(len(b))]
    elif m == 2: b += bytes([rng.randrange(256)])
    else:
        i = rng.randrange(len(b)); b[i] ^= 1 << rng.randrange(8)
    return bytes(b)

def a_cert():
    c = rng.choice(REAL)
    r = rng.random()
    if r < 0.45: return c
    if r < 0.75: return mutate_tree(c)
    if r < 0.85: return v1_of(c)
    if r < 0.95: return raw_mutate(c)
    return bytes(rng.randrange(256) for _ in range(rng.randint(0, 40)))

def b64_lines(der, nl):
    s = base64.b64encode(der).decode()
    w = rng.choice([64, 76, 1000])
    return nl.join(s[i:i + w] for i in range(0, len(s), w))

def pem_block(nl):
    label = rng.choices(['CERTIFICATE', 'PRIVATE KEY', 'X509 CRL', 'FOO', 'CERTIFICATE REQUEST', 'TRUSTED CERTIFICATE'], [8, 1, 1, 1, 1, 1])[0]
    der = a_cert()
    begin = f'-----BEGIN {label}-----'
    end = f'-----END {label}-----'
    body = b64_lines(der, nl)
    r = rng.random()
    if r < 0.05: begin = '  ' + begin
    elif r < 0.1: end = ' ' + end
    elif r < 0.13: begin = begin + ' - '
    elif r < 0.16: begin = begin[:-1]
    elif r < 0.19: begin = f'-----BEGIN {label}----- \t'
    elif r < 0.22: end = end + 'trailing'
    elif r < 0.25: end = end[:-2]
    elif r < 0.28: body = body[:-1] + rng.choice(['!', '=', '==', '@', '\xe9'])
    elif r < 0.31: body = body[:4] + '=' + body[4:]
    elif r < 0.34: body = body.replace('A', ' A', 3)
    elif r < 0.37: end = ''
    elif r < 0.39: body = ''
    elif r < 0.42: begin = '-----BEGIN -----'
    return (begin + nl + body + nl + end + nl).encode('latin-1')

def pem_file():
    nl = rng.choice(['\n', '\r\n', '\r', '\n'])
    out = b''
    if rng.random() < 0.3: out += rng.choice([b'# comment caf\xe9\n', b'text\n', b'\xff\xfe junk\n', b'\n\n'])
    for _ in range(rng.choices([0, 1, 2, 3], [1, 6, 3, 1])[0]):
        out += pem_block(nl)
        if rng.random() < 0.2: out += rng.choice([b'between\n', b'\xe9\n', b''])
    if rng.random() < 0.1: out = out[:rng.randrange(len(out) + 1)]
    return out

GOOD = b'-----BEGIN CERTIFICATE-----\n' + b64_lines(REAL[0], '\n').encode() + b'\n-----END CERTIFICATE-----\n'

def build(root, sub):
    """A random tree of PEM files and links under root/sub; returns the paths made."""
    d = os.path.join(root, sub)
    os.makedirs(d, exist_ok=True)
    made = []
    for i in range(rng.randint(0, 6)):
        name = rng.choice(['a', 'b', 'c', 'z', '0', 'Q', 'x.pem', 'y.crt', 'caf\xe9', 'k%d' % i]) + str(i)
        p = os.path.join(d, name)
        k = rng.random()
        if k < 0.6 or not made:
            open(p, 'wb').write(pem_file())
        elif k < 0.7: os.symlink(rng.choice(made), p)
        elif k < 0.75: os.symlink(os.path.join(d, 'nowhere'), p)
        elif k < 0.82: os.link(rng.choice([m for m in made if os.path.isfile(m) and not os.path.islink(m)] or [made[0]]), p) if any(os.path.isfile(m) and not os.path.islink(m) for m in made) else open(p, 'wb').write(GOOD)
        elif k < 0.88: os.symlink('/etc/shadow', p)
        elif k < 0.93: os.makedirs(p)
        else: os.symlink(d, p)
        made.append(p)
    return made

ENVBASE = {'PATH': '/usr/bin:/bin', 'NO_COLOR': '1', 'HTTPS_PROXY': 'http://127.0.0.1:9', 'HTTP_PROXY': 'http://127.0.0.1:9'}

def run(binary, scen, mode, env):
    d = tempfile.mkdtemp(prefix='h.')
    for s in ['home', 'proj', 'tmp']: os.makedirs(os.path.join(d, s))
    e = dict(ENVBASE, HOME=d + '/home', TMPDIR=d + '/tmp', XDG_CONFIG_HOME=d + '/home/.config', XDG_DATA_HOME=d + '/home/.local/share', XDG_STATE_HOME=d + '/home/.local/state', XDG_CACHE_HOME=d + '/home/.cache')
    e.update(env)
    if mode == 'etc':
        cmd = ['unshare', '-rmn', 'sh', '-c', 'mount -t tmpfs none /etc/ssl && cp -a "$0"/. /etc/ssl/ && exec "$1" -vv version', scen, binary]
    else:
        cmd = ['unshare', '-rn', binary, '-vv', 'version']
    p = subprocess.run(cmd, cwd=d + '/proj', env=e, capture_output=True, timeout=60)
    shutil.rmtree(d)
    lines = [l for l in p.stderr.decode('utf-8', 'replace').splitlines() if any(k in l for k in ['CA root', 'certificate', 'builder', 'panicked'])]
    # The timestamp prefix differs from run to run.
    return [l.split(' ', 1)[1] if l[:2] == '20' else l for l in lines]

def compare(name, base, scen, mode, env):
    o = run(ORACLE, scen, mode, env)
    p = run(PORT, scen, mode, env)
    if o != p:
        print('DIFF %s mode %s env %s' % (name, mode, env))
        print('  oracle:', o)
        print('  port:  ', p)
        return False
    return True

def pem_of(der, nl='\n'):
    return ('-----BEGIN CERTIFICATE-----' + nl + b64_lines(der, nl) + nl + '-----END CERTIFICATE-----' + nl).encode()

def named(name, base):
    """The review's cases; returns (scen, mode, env)."""
    certs = os.path.join(base, 'ssl', 'certs')
    os.makedirs(certs)
    scen = os.path.join(base, 'ssl')
    good, other = REAL[0], REAL[1]
    if name == 'dangling_probed_file':
        os.symlink('/nowhere/ca.pem', os.path.join(certs, 'ca-certificates.crt'))
        open(os.path.join(scen, 'cert.pem'), 'wb').write(pem_of(good))
        return scen, 'etc', {}
    if name == 'dangling_probed_file_only':
        os.symlink('/nowhere/ca.pem', os.path.join(certs, 'ca-certificates.crt'))
        return scen, 'etc', {}
    if name == 'unreadable_file_behind_two_links':
        os.symlink('/etc/shadow', os.path.join(certs, 'u.pem'))
        os.symlink(os.path.join(certs, 'u.pem'), os.path.join(certs, 'l1.pem'))
        os.symlink(os.path.join(certs, 'u.pem'), os.path.join(certs, 'l2.pem'))
        open(os.path.join(certs, 'g.pem'), 'wb').write(pem_of(good))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    if name == 'unreadable_file_named_and_linked':
        os.symlink('/etc/shadow', os.path.join(certs, 'u.pem'))
        os.symlink(os.path.join(certs, 'u.pem'), os.path.join(certs, 'l1.pem'))
        open(os.path.join(certs, 'g.pem'), 'wb').write(pem_of(good))
        return scen, 'env', {'SSL_CERT_FILE': os.path.join(certs, 'l1.pem'), 'SSL_CERT_DIR': certs}
    if name == 'latin1_comment':
        open(os.path.join(certs, 'a.pem'), 'wb').write(b'# caf\xe9\n' + pem_of(good))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    if name == 'indented_markers':
        open(os.path.join(certs, 'a.pem'), 'wb').write(b'  ' + pem_of(good).replace(b'\n-----END', b'\n  -----END'))
        open(os.path.join(certs, 'b.pem'), 'wb').write(pem_of(other))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    if name == 'certificate_webpki_refuses':
        open(os.path.join(certs, 'a.pem'), 'wb').write(pem_of(good) + pem_of(b'0\x00'))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    if name == 'only_refused_certificates':
        open(os.path.join(certs, 'a.pem'), 'wb').write(pem_of(good[:-1]))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    if name == 'v1_certificate':
        # Without its version and extensions: webpki's v1 reader takes it. With the extensions
        # left: refused.
        open(os.path.join(certs, 'a.pem'), 'wb').write(pem_of(v1_of(good)))
        t = parse(good)
        del t[0][1][0][1][0]
        open(os.path.join(certs, 'b.pem'), 'wb').write(pem_of(enc(t)))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    if name == 'long_form_lengths':
        # An unknown, non-critical extension holding an OCTET STRING of 127 bytes, its length in
        # the long form `81 7f` (webpki refuses it: not the shortest form), in the short form
        # `7f`, and one of 128 bytes as `81 80` (both taken).
        v3 = [c for c in REAL if parse(c)[0][1][0][1][-1][0] == 0xa3]
        for fname, cert, ext_value in (('a.pem', v3[0], b'\x04\x81\x7f' + b'\x00' * 127),
                                       ('b.pem', v3[1], b'\x04\x7f' + b'\x00' * 127),
                                       ('c.pem', v3[2], b'\x04\x81\x80' + b'\x00' * 128)):
            t = parse(cert)
            exts = t[0][1][0][1][-1][1][0][1]
            exts.append([0x30, [[0x06, b'\x2a\x03\x04'], [None, ext_value]]])
            open(os.path.join(certs, fname), 'wb').write(pem_of(enc(t)))
        return scen, 'env', {'SSL_CERT_DIR': certs}
    raise ValueError(name)

NAMED = ['dangling_probed_file', 'dangling_probed_file_only', 'unreadable_file_behind_two_links',
         'unreadable_file_named_and_linked', 'latin1_comment', 'indented_markers',
         'certificate_webpki_refuses', 'only_refused_certificates', 'v1_certificate',
         'long_form_lengths']

def random_case():
    base = tempfile.mkdtemp(prefix='gca.')
    try:
        mode = rng.choice(['etc', 'env', 'env'])
        env = {}
        if mode == 'etc':
            scen = os.path.join(base, 'ssl')
            os.makedirs(scen)
            files = build(scen, 'certs')
            # A probed file: real, dangling, a link to a directory, a link into certs/, or none.
            k = rng.random()
            if k < 0.3: os.symlink('/nowhere/ca.pem', os.path.join(scen, 'certs', 'ca-certificates.crt'))
            elif k < 0.6: open(os.path.join(scen, 'cert.pem'), 'wb').write(pem_file())
            elif k < 0.7: os.symlink('certs', os.path.join(scen, 'cert.pem'))
            elif k < 0.8 and files: os.symlink(files[0], os.path.join(scen, 'ca-bundle.pem'))
            if rng.random() < 0.3: env['SSL_CERT_DIR'] = rng.choice(['/etc/ssl', '/nowhere', '/etc/ssl/certs'])
        else:
            scen = base
            files = build(base, 'd1') + build(base, 'd2')
            if rng.random() < 0.6:
                env['SSL_CERT_FILE'] = rng.choice(files + [base + '/missing', base + '/d1', '']) if files else base + '/missing'
            if rng.random() < 0.7 or 'SSL_CERT_FILE' not in env:
                env['SSL_CERT_DIR'] = rng.choice([base + '/d1', base + '/d1:' + base + '/d2', ':' + base + '/d2:', base + '/nodir:' + base + '/d1', base + '/d1/:' + base + '/d1'])
        return base, scen, mode, env
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)
        raise

def main():
    global rng
    bad = total = 0
    for name in NAMED:
        base = tempfile.mkdtemp(prefix='gca.')
        try:
            scen, mode, env = named(name, base)
            total += 1
            bad += not compare(name, base, scen, mode, env)
        finally:
            shutil.rmtree(base, ignore_errors=True)
    for seed in range(1, SEEDS + 1):
        rng = random.Random(seed)
        for i in range(CASES):
            base, scen, mode, env = random_case()
            try:
                total += 1
                bad += not compare('seed %d case %d' % (seed, i), base, scen, mode, env)
            finally:
                shutil.rmtree(base, ignore_errors=True)
    print('ca_fuzz.py: %d cases, %d differ' % (total, bad))
    return 1 if bad else 0

sys.exit(main())
