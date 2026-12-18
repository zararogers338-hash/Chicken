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
    let a = new Float64Array(90*90)
    let b = new Float64Array(90*90)
    let i = 0
    let j = 0
    let t = 0
    while (read() < 255) {
        i = 0
        while (i < 90) {
            j = 0
            while (j < 90) {
                a[i*90+j] = Number(i*(j+2)+2)/90.0
                b[i*90+j] = Number(i*(j+3)+3)/90.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        t = 0
        while (t < 40) {
            i = 1
            while (i < 89) {
                j = 1
                while (j < 89) {
                    b[i*90+j] = 0.2 * (a[i*90+j] + a[i*90+j-1] + a[i*90+j+1] + a[(i+1)*90+j] + a[(i-1)*90+j])
                    j = j+1
                }
                i = i+1
            }
            i = 1
            while (i < 89) {
                j = 1
                while (j < 89) {
                    a[i*90+j] = 0.2 * (b[i*90+j] + b[i*90+j-1] + b[i*90+j+1] + b[(i+1)*90+j] + b[(i-1)*90+j])
                    j = j+1
                }
                i = i+1
            }
            t = t+1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(a)
    }
}
main()
