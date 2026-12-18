# Read the compiler/runtime diagnostic, then the relevant line of the source file.
# Called with LC_ALL=C so byte columns work even after a UTF-8 literal.
BEGIN {
    file = ENVIRON["CHICKEN_SOURCE"]
    split("math random string collections csv ml os fs net task json http regex datetime db async ffi dataset num table bits buffer", lib, " ")
    mf = ENVIRON["CHICKEN_MODULES"]
    if (mf != "") {
        while ((getline row < mf) > 0) {
            split(row, parts, "\t")
            module[parts[1]] = parts[2]
        }
        close(mf)
    }
}
FILENAME == ARGV[1] {
    if ($1 == "CHICKEN" && $2 == "error" && $4 == "at") {
        split($5, pos, ":")
        line = pos[1] + 0
        column = pos[2] + 0
        detail[1] = "invalid or truncated glyph"
        detail[2] = "missing whitespace between instructions"
        detail[3] = "invalid opcode"
        detail[4] = "unmatched loop delimiter"
        detail[5] = "duplicate or out-of-range label"
        detail[6] = "address out of range"
        detail[7] = "invalid instruction operand"
        detail[8] = "program too large"
        detail[9] = "undefined label"
        if (file ~ /\.feed$/) {
            # One core group per instruction including LABEL, ignoring comments.
            target = line
            code = $3
            line = 0
        } else printf "%s:%d:%d: %s (%s)\n", file, line, column, $0, detail[$3]
        next
    }
    if (match($0, /^Chicken E[0-9][0-9][0-9][0-9] at [0-9]+:[0-9]+/)) {
        split(substr($0, 18, RLENGTH - 17), pos, ":")
        line = pos[1] + 0
        column = pos[2] + 0
        id = int(line / 1000000)
        if (file ~ /[.]kun$/ && (id in module)) {
            file = module[id]
            line %= 1000000
            # Egg may have released the package lock before the fault.
            # Keep the original display name, read the captured source.
            snapshot = ENVIRON["EGG_DIAGNOSTIC_DIR"]
            ARGV[2] = (snapshot == "" ? file : snapshot "/" id ".kun")
        } else if (file ~ /[.]kun$/ && (id in lib) && ENVIRON["CHICKEN_LIB"] != "") {
            line %= 1000000
            file = ENVIRON["CHICKEN_LIB"] "/" lib[id] ".kun"
            ARGV[2] = file
        }
        code = substr($0, 9, 5)
        reason = substr($0, RLENGTH+1)
        if (file ~ /[.]kun$/ && code == "E0513" && reason ~ /unknown field '__g(opt|res|e[0-9]+)'/) {
            code = "E0826"
            expected = (reason ~ /__gopt/ ? "Option" : (reason ~ /__gres/ ? "Result" : "the selected enum"))
            reason = ": match subject must belong to " expected
        }
        if (file ~ /[.]kun$/ && code == "E0503" && reason ~ /expected '__g[0-9]+', got '__g[0-9]+'/)
            reason = ": incompatible concrete types; check the enum or type arguments"
        printf "%s:%d:%d: %s%s\n", file, line, column, (file ~ /[.]kun$/ ? "Kun " code : substr($0, 1, 13)), reason
    } else print
    next
}
target {
    last = FNR
    if ($0 ~ /^[ \t\r]*(#|$)/) next
    if (code == 4) {
        if ($0 ~ /^[ \t\r]*BEGIN([ \t\r#]|$)/) {
            open_line[++depth] = FNR
            open_col[depth] = match($0, /[^ \t\r]/)
        } else if ($0 ~ /^[ \t\r]*END([ \t\r#]|$)/ && depth) depth--
    }
    if (++group < target) next
    line = FNR
    column = match($0, /[^ \t\r]/)
    printf "%s:%d:%d: CHICKEN error %d (%s)\n", file, line, column, code, detail[code]
    target = 0
}
!line { exit }
FNR == line {
    sub(/\r$/, "")
    # Keep byte columns exact without relying on the terminal width of Unicode.
    # On long/UTF-8 lines clip the excerpt to the token under the caret.
    prefix = substr($0, 1, column - 1)
    suffix = substr($0, column)
    if (length(prefix)>90 || prefix ~ /[^\t -~]/) {
        prefix = "... "
        if (suffix == "") suffix = "<end of line>"
    }
    gsub(/[\001-\010\013-\037\177]/, "?", suffix)
    if (length(suffix)>110) suffix=substr(suffix,1,107) "..."
    printf "  %d | %s%s\n", line, prefix, suffix
    gsub(/[^\t]/, " ", prefix)
    printf "  %*s | %s^\n", length(line), "", prefix
    exit
}

# The core compiler detects an unclosed BEGIN only after reading EOF.
END {
    if (!target) exit
    if (code == 4 && depth > 0)
        printf "%s:%d:%d: CHICKEN error 4 (BEGIN without END)\n", file, open_line[depth], open_col[depth]
    else
        printf "%s:%d:1: CHICKEN error %d (%s)\n", file, last+1, code, detail[code]
}
