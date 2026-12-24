# Validate once per invocation. Fixed ports take precedence over hosts and subnets.
function ipv4(ip,    a,i,v) {
    if (split(ip,a,"[.]") != 4) return -1
    for (i=1; i<=4; i++) {
        if (a[i] !~ /^(0|[1-9][0-9]*)$/ || a[i]+0 > 255) return -1
        v = v*256 + a[i]
    }
    return v
}

function port(p) { return p ~ /^[1-9][0-9]*$/ && p+0 <= 65535 }

function sample(count,    i,j,k,x,skip,limit,used,ips) {
    srand()
    skip = ipv4(exclude)
    for (i=1; i<=nets; i++) {
        limit = size[i] - (skip >= base[i] && skip < base[i]+size[i])
        for (j=0; j<count && j<limit; j++) {
            do x = int(rand()*size[i]); while (used[i,x] || base[i]+x == skip)
            used[i,x] = 1
            x += base[i]
            ips[++k] = sprintf("%d.%d.%d.%d", x/16777216, x/65536%256, x/256%256, x%256)
        }
    }
    while (k) {
        i = 1 + int(rand()*k)
        x = ips[i]
        if (!(x in pinned) && !(x in hosts) && !seen[x]++) print x
        ips[i] = ips[k--]
    }
}

BEGIN {
    n = split(ports " " fallback, list)
    for (i=1; i<=n; i++) {
        if (!port(list[i])) exit 1
        allowed[list[i]] = 1
    }
    n = split(endpoints, list)
    if (!n) exit 1
    for (i=1; i<=n; i++) {
        ep = list[i]
        if (configured[ep]++) continue
        split(ep, parts, /[:\/]/)
        ip = ipv4(parts[1])
        if (ip < 0) exit 1
        if (ep ~ /:/) {
            if (ep !~ /^[0-9.]+:[0-9]+$/ || !port(parts[2])) exit 1
            fixed[ep] = 1
            pinned[parts[1]] = 1
            continue
        }
        if (ports !~ /[0-9]/) exit 1
        if (ep !~ /\//) { hosts[ep] = 1; continue }
        if (ep !~ /^[0-9.]+\/(0|[1-9][0-9]?)$/ || parts[2]+0 > 32) exit 1
        base[++nets] = ip
        size[nets] = 1
        for (j=parts[2]; j<32; j++) size[nets] *= 2
        if (ip % size[nets]) exit 1
    }
    if (action == "hosts") {
        for (i=1; i<=n; i++)
            if (list[i] in hosts && !(list[i] in pinned) && !seen[list[i]]++) printf "%s ", list[i]
        exit
    }
    if (action != "filter") { sample(action); exit }
}

!seen[$0]++ {
    if ($0 in fixed) { print; next }
    if (split($0, parts, ":") != 2 || !(parts[2] in allowed)) next
    if (parts[1] in pinned) next
    if (parts[1] in hosts) { print; next }
    ip = ipv4(parts[1])
    for (i=1; i<=nets; i++)
        if (ip >= base[i] && ip < base[i]+size[i]) { print; next }
}
