// PolyBench/C 4.2.1 beta JavaScript port, SMALL. See ../LICENSE.txt.
'use strict';
const fs = require('node:fs')
const token = Buffer.alloc(1)
const read = () => fs.readSync(0,token,0,1,null) === 1 ? token[0] : 255
const send = v => fs.writeSync(1,String(v)+'\n')
function digest(values) {
    const bits = new BigUint64Array(values.buffer)
    let h = 1469598103934665603n
    let g = 7809847782465536322n
    let j = 0
    j = 0
    while (j < values.length) {
        let v = bits[j]
        h = BigInt.asUintN(64,h*1099511628211n + v)
        g = BigInt.asUintN(64,g*11400714819323198485n + v)
        j = j+1
    }
    send(h)
    send(g)
}

function main() {
    let ex = new Float64Array(60*80)
    let ey = new Float64Array(60*80)
    let hz = new Float64Array(60*80)
    let fict = new Float64Array(40)
    let t = 0
    let i = 0
    let j = 0
    while (read() < 255) {
        i = 0
        while (i < 40) {
            fict[i] = Number(i)
            i = i+1
        }
        i = 0
        while (i < 60) {
            j = 0
            while (j < 80) {
                ex[i*80+j] = Number(i*(j+1))/60.0
                ey[i*80+j] = Number(i*(j+2))/80.0
                hz[i*80+j] = Number(i*(j+3))/60.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        t = 0
        while (t < 40) {
            j = 0
            while (j < 80) {
                ey[j] = fict[t]
                j = j+1
            }
            i = 1
            while (i < 60) {
                j = 0
                while (j < 80) {
                    ey[i*80+j] = ey[i*80+j] - 0.5*(hz[i*80+j] - hz[i*80+j-80])
                    j = j+1
                }
                i = i+1
            }
            i = 0
            while (i < 60) {
                j = 1
                while (j < 80) {
                    ex[i*80+j] = ex[i*80+j] - 0.5*(hz[i*80+j] - hz[i*80+j-1])
                    j = j+1
                }
                i = i+1
            }
            i = 0
            while (i < 59) {
                j = 0
                while (j < 79) {
                    hz[i*80+j] = hz[i*80+j] - 0.7*(ex[i*80+j+1] - ex[i*80+j] + ey[i*80+j+80] - ey[i*80+j])
                    j = j+1
                }
                i = i+1
            }
            t = t+1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(ex)
        digest(ey)
        digest(hz)
    }
}
main()
