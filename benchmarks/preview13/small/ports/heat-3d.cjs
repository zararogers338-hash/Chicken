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
    let a = new Float64Array(20*20*20)
    let b = new Float64Array(20*20*20)
    let i = 0
    let j = 0
    let k = 0
    let t = 0
    while (read() < 255) {
        i = 0
        while (i < 20) {
            j = 0
            while (j < 20) {
                k = 0
                while (k < 20) {
                    a[i*400+j*20+k] = Number((i+j+20-k)*10)/20.0
                    b[i*400+j*20+k] = a[i*400+j*20+k]
                    k = k+1
                }
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        t = 1
        while (t < 41) {
            i = 1
            while (i < 19) {
                j = 1
                while (j < 19) {
                    k = 1
                    while (k < 19) {
                        b[i*400+j*20+k] = 0.125*(a[i*400+j*20+k+400] - 2.0*a[i*400+j*20+k] + a[i*400+j*20+k-400]) + 0.125*(a[i*400+j*20+k+20] - 2.0*a[i*400+j*20+k] + a[i*400+j*20+k-20]) + 0.125*(a[i*400+j*20+k+1] - 2.0*a[i*400+j*20+k] + a[i*400+j*20+k-1]) + a[i*400+j*20+k]
                        k = k+1
                    }
                    j = j+1
                }
                i = i+1
            }
            i = 1
            while (i < 19) {
                j = 1
                while (j < 19) {
                    k = 1
                    while (k < 19) {
                        a[i*400+j*20+k] = 0.125*(b[i*400+j*20+k+400] - 2.0*b[i*400+j*20+k] + b[i*400+j*20+k-400]) + 0.125*(b[i*400+j*20+k+20] - 2.0*b[i*400+j*20+k] + b[i*400+j*20+k-20]) + 0.125*(b[i*400+j*20+k+1] - 2.0*b[i*400+j*20+k] + b[i*400+j*20+k-1]) + b[i*400+j*20+k]
                        k = k+1
                    }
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
