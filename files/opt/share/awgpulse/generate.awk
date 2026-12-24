# Adapted from WARPSCOUT 0.19.0 (pools.go, warp.go and i1gen.go).
function pick(lo, hi) { return lo + int(rand() * (hi - lo + 1)) }

# Sample without replacement, including .0 and .255, then shuffle for port discovery.
function addresses(    p,n,i,j,k,a,used,ips) {
    n = split("8.6.112 8.34.70 8.34.146 8.35.211 8.39.125 8.39.204 8.39.214 8.47.69 " \
              "162.159.192 162.159.195 188.114.96 188.114.97 188.114.98 188.114.99", p)
    for (i = 1; i <= n; i++)
        for (j = 1; j <= count; j++) {
            do a = p[i] "." pick(0, 255); while (a in used)
            used[a] = 1
            ips[++k] = a
        }
    while (k > 0) {
        i = pick(1, k)
        print ips[i]
        ips[i] = ips[k--]
    }
}

function bytes(s,    i,b) {
    for (i = 1; i <= length(s); i++) b = b sprintf("%02x", ord[substr(s,i,1)])
    return b
}
function block(s) { return "<b 0x" bytes(s) ">" }

function packet(type, host,    i,n,q,labels,ip) {
    if (type == "quic") return quic[pick(1, records)]
    if (type == "quic-ozon") return ozon
    if (type == "dns-icloud") return "<r 2><b 0x858000010001000000000669636c6f756403636f6d0000010001c00c000100010000105a00044d583737>"
    if (type == "stun") {
        n = pick(4,8) * 4
        return sprintf("<b 0x0001%04x2112a442><r 12><b 0x8022%04x><rc %d>", n+4, n, n)
    }
    for (i = 1; i < 128; i++) ord[sprintf("%c", i)] = i
    if (type == "dns") {
        n = split(host, labels, "[.]")
        for (i = 1; i <= n; i++) q = q sprintf("%02x", length(labels[i])) bytes(labels[i])
        n = pick(60,180)
        return "<r 2><b 0x01000001000000000001><b 0x" q "0000010001>" \
               sprintf("<b 0x000029100000000000%04x000c%04x><r %d>", n+4, n, n)
    }
    if (type == "sip-invite") {
        return block("INVITE sip:bob@biloxi.com SIP/2.0\r\nVia: SIP/2.0/UDP pc33.atlanta.com;branch=z9hG4bK") "<rc 9>" \
               block("\r\nMax-Forwards: 70\r\nTo: Bob <sip:bob@biloxi.com>\r\nFrom: Alice <sip:alice@atlanta.com>;tag=") "<rd 10>" \
               block("\r\nCall-ID: ") "<rc 14>" block("@pc33.atlanta.com\r\nCSeq: ") "<rd 6>" \
               block(" INVITE\r\nContact: <sip:alice@pc33.atlanta.com>\r\nContent-Type: application/sdp\r\nContent-Length: 0\r\n\r\n")
    }
    if (type != "sip-options") exit 1
    ip = "192.168." pick(0,255) "." pick(2,254)
    return block("OPTIONS sip:" host " SIP/2.0\r\n") \
           block("Via: SIP/2.0/UDP " ip ":5060;branch=z9hG4bK") "<rc 10>" \
           block("\r\nFrom: <sip:") "<rc 8>" block("@" host ">;tag=") "<rd 6>" \
           block("\r\nTo: <sip:" host ">\r\nCall-ID: ") "<rc 16>" \
           block("@" host "\r\nCSeq: ") "<rd 4>" \
           block(" OPTIONS\r\nMax-Forwards: 70\r\nUser-Agent: PJSIP/2.13\r\nContent-Length: 0\r\n\r\n")
}

BEGIN {
    srand()
    if (count) { addresses(); exit }
}
FILENAME ~ /quic-ozon[.]txt$/ { ozon = $0; next }
{ quic[++records] = $0 }
END {
    if (!count) {
        if (!records || !ozon) exit 1
        nprofiles = split("dns quic quic-ozon sip-options sip-invite stun dns-icloud", profiles)
        split("www.apple.com www.google.com www.microsoft.com cdn.jsdelivr.net", hosts)
        if (!profile) {
            do profile = profiles[pick(1,nprofiles)]; while (profile == previous)
        }
        jc = pick(4,6)
        low = pick(10,50)
        print profile, jc, low, low + pick(20,100), "0 0 1 2 3 4 0 0", "\"" packet(profile, hosts[pick(1,4)]) "\""
    }
}
