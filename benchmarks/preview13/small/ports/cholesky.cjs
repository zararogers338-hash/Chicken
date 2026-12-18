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
    for (let row=0; row<120; ++row) {
        for (let j=row*120; j<=row*120+row; ++j) {
            h = BigInt.asUintN(64,h*1099511628211n + bits[j])
            g = BigInt.asUintN(64,g*11400714819323198485n + bits[j])
        }
    }
    send(h)
    send(g)
}
function main() {
    let a = new Float64Array(120*120)
    let gram = new Float64Array(120*120)
    let i = 0
    let j = 0
    let k = 0
    let r = 0
    let s = 0
    let t = 0
    while (read() < 255) {
        i = 0
        while (i < 120) {
            j = 0
            while (j <= i) {
                a[i*120+j] = (0.0-(j%120))/120.0 + 1.0
                j = j+1
            }
            while (j < 120) {
                a[i*120+j] = 0.0
                j = j+1
            }
            a[i*120+i] = 1.0
            i = i+1
        }
        r = 0
        while (r < 120) {
            s = 0
            while (s < 120) {
                gram[r*120+s] = 0.0
                s = s+1
            }
            r = r+1
        }
        t = 0
        while (t < 120) {
            r = 0
            while (r < 120) {
                s = 0
                while (s < 120) {
                    gram[r*120+s] = gram[r*120+s] + a[r*120+t]*a[s*120+t]
                    s = s+1
                }
                r = r+1
            }
            t = t+1
        }
        r = 0
        while (r < 120) {
            s = 0
            while (s < 120) {
                a[r*120+s] = gram[r*120+s]
                s = s+1
            }
            r = r+1
        }
        send(1)
        if (read() !== 2) process.exit(62)
        i = 0
        while (i < 120) {
            j = 0
            while (j < i) {
                k = 0
                while (k < j) {
                    a[i*120+j] = a[i*120+j] - a[i*120+k]*a[j*120+k]
                    k = k+1
                }
                a[i*120+j] = a[i*120+j] / a[j*120+j]
                j = j+1
            }
            k = 0
            while (k < i) {
                a[i*120+i] = a[i*120+i] - a[i*120+k]*a[i*120+k]
                k = k+1
            }
            a[i*120+i] = Math.sqrt(a[i*120+i])
            i = i+1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(a)
    }
}
main()
