// PolyBench/C 4.2.1 beta JavaScript port, SMALL. See ../LICENSE.txt.
'use strict';
const fs = require('node:fs')
const token = Buffer.alloc(1)
const read = () => fs.readSync(0,token,0,1,null) === 1 ? token[0] : 255
const send = v => fs.writeSync(1,String(v)+'\n')
function digest(values) {
    let h = 1469598103934665603n
    let g = 7809847782465536322n
    let j = 0
    let row = 0
    row = 0
    while (row < 180) {
        j = row*180+row
        while (j < (row+1)*180) {
            let v = BigInt(values[j])
            h = BigInt.asUintN(64,h*1099511628211n + v)
            g = BigInt.asUintN(64,g*11400714819323198485n + v)
            j = j+1
        }
        row = row+1
    }
    send(h)
    send(g)
}

function main() {
    let seq = new Int32Array(180)
    let table = new Int32Array(180*180)
    let i = 0
    let j = 0
    let k = 0
    let best = 0
    let candidate = 0
    while (read() < 255) {
        i = 0
        while (i < 180) {
            seq[i] = (i+1)%4
            i = i+1
        }
        i = 0
        while (i < 180) {
            j = 0
            while (j < 180) {
                table[i*180+j] = 0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        i = 179
        while (i >= 0) {
            j = i+1
            while (j < 180) {
                best = table[i*180+j]
                if (table[i*180+j-1] > best) { best = table[i*180+j-1] }
                if (table[(i+1)*180+j] > best) { best = table[(i+1)*180+j] }
                candidate = table[(i+1)*180+j-1]
                if (i < j-1 && seq[i]+seq[j] === 3) { candidate = candidate+1 }
                if (candidate > best) { best = candidate }
                k = i+1
                while (k < j) {
                    candidate = table[i*180+k] + table[(k+1)*180+j]
                    if (candidate > best) { best = candidate }
                    k = k+1
                }
                table[i*180+j] = best
                j = j+1
            }
            i = i-1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(table)
    }
}
main()
