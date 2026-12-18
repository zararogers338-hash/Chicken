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
    j = 0
    while (j < values.length) {
        let v = BigInt(values[j])
        h = BigInt.asUintN(64,h*1099511628211n + v)
        g = BigInt.asUintN(64,g*11400714819323198485n + v)
        j = j+1
    }
    send(h)
    send(g)
}

function main() {
    let path = new Int32Array(180*180)
    let i = 0
    let j = 0
    let k = 0
    let candidate = 0
    while (read() < 255) {
        i = 0
        while (i < 180) {
            j = 0
            while (j < 180) {
                path[i*180+j] = i*j%7+1
                if ((i+j)%13 === 0 || (i+j)%7 === 0 || (i+j)%11 === 0) { path[i*180+j] = 999 }
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        k = 0
        while (k < 180) {
            i = 0
            while (i < 180) {
                j = 0
                while (j < 180) {
                    candidate = path[i*180+k] + path[k*180+j]
                    if (candidate < path[i*180+j]) { path[i*180+j] = candidate }
                    j = j+1
                }
                i = i+1
            }
            k = k+1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(path)
    }
}
main()
