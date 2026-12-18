# LC_ALL=C awk -v status="$rc" -f hcl-trace.awk core.feed trace.tsv
# CHICKEN_SOURCE is the original HCL path. Keep paths out of awk -v escapes.
BEGIN {
    source = ENVIRON["CHICKEN_SOURCE"]
    iskun = (source ~ /[.]kun$/)
    split("math random string collections csv ml os fs net task json http regex datetime db async ffi dataset num table bits buffer", lib, " ")
    mf = ENVIRON["CHICKEN_MODULES"]
    if (mf != "") {
        while ((getline row < mf) > 0) {
            split(row, parts, "\t")
            module[parts[1]] = parts[2]
        }
        close(mf)
    }
    pc = depth = 0
    if (status == 0)
        print "Trace: PC, opcode, depth, top, file:line:byte-column, function"
}

# LABELs and comments emit no bytecode. #@ 0 0 - resumes generated code.
FILENAME == ARGV[1] {
    sub(/\r$/, "")
    if ($1 == "#@") {
        id = int($2 / 1000000)
        if (iskun && (id in module)) {
            loc = module[id] ":" ($2 % 1000000) ":" $3
        } else if (iskun && (id in lib)) {
            loc = ENVIRON["CHICKEN_LIB"] "/" lib[id] ".kun:" ($2 % 1000000) ":" $3
        } else loc = $2 > 0 ? (source ":" $2 ":" $3) : ""
        fn = $4
    }
    if (!NF || $1 ~ /^#/ || $1 == "LABEL") next
    if (loc != "") {
        where[pc] = loc
        name[pc] = fn
    }
    pc++
    next
}

function trace_row(i) {
    return $1 "\t" $2 "\t" $3 "\t" $4 "\t" \
        ((i in where) ? where[i] "\t" name[i] : "<generated>\t-")
}

# egg records instructions *before* execution. ERR writes one byte to the
# same fd. A digit can look like part of the next PC; LF is an empty record.
function diagnostic(msg,    tag,coords,id,orig) {
    if (iskun && match(msg, /^Chicken E[0-9]+ at [0-9]+:[0-9]+/)) {
        tag=substr(msg,1,RLENGTH)
        split(substr(tag,18),coords,":")
        id=int(coords[1]/1000000)
        if (id in module) orig=module[id]
        else if (id in lib) orig=ENVIRON["CHICKEN_LIB"] "/" lib[id] ".kun"
        if (orig!="") return "Kun " substr(msg,9,5) " at " orig ":" (coords[1]%1000000) ":" coords[2] substr(msg,length(tag)+1)
        sub(/^Chicken /,"Kun ",msg)
    }
    return msg
}
pending {
    pending = 0
    if (!length($0)) {
        print diagnostic(message)
        message = ""
        next
    }
    message = message substr($0, 1, 1)
    $0 = substr($0, 2)
    if (!length($0)) next
}

# Pass through VM diagnostics that are not trace records.
NF < 3 || $1 !~ /^[0-9]+$/ || $2 !~ /^[0-9]+$/ || $3 !~ /^[0-9]+$/ {
    if (iskun) sub(/^Chicken E/, "Kun E")
    print message $0
    message = ""
    next
}

{
    pc = $1 + 0
    op = $2 + 0
    top = $4
    pending = (op == 39 && NF == 4 && top <= 255)
    if (status == 0) {
        print trace_row(pc)
        next
    }

    # A generated helper occupies a VM frame but has no HCL location.
    # Remember the caller's last mapped PC until the matching RET.
    if (pc in where) frame[depth] = pc
    if (op == 30) depth++
    if (op == 31 && depth > 0) {
        delete frame[depth]
        depth--
    }
    tail[rows % 12] = trace_row(pc)
    rows++
}

END {
    if (length(message)) print diagnostic(message)
    if (status == 0 || !rows) exit

    # HALTV with a valid status is an explicit (exit ...), even for 70.
    if (status != 70 || (op == 44 && top == 70)) {
        for (i = (rows > 12 ? rows - 12 : 0); i < rows; i++) print tail[i % 12]
        exit
    }
    for (i = depth; i >= 0; i--) {
        if (!(i in frame)) continue
        p = frame[i]
        if (!shown) {
            printf "%s: runtime fault near %s (PC %d)\n", (iskun ? "Kun" : "Chicken"), where[p], p
            print (iskun ? "Kun call stack:" : "HCL call stack:")
        }
        if (++shown > 32) {
            print "  ..."
            break
        }
        printf "  at %s (%s)\n", name[p], where[p]
    }
    if (!shown)
        printf "Chicken: runtime fault in generated code (PC %d)\n", pc
}
