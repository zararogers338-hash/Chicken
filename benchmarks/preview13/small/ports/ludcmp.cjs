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
    for (let j=0; j<bits.length; ++j) {
        h = BigInt.asUintN(64,h*1099511628211n + bits[j])
        g = BigInt.asUintN(64,g*11400714819323198485n + bits[j])
    }
    send(h)
    send(g)
}
function main() {
    let a = new Float64Array(120*120)
    let gram = new Float64Array(120*120)
    let b = new Float64Array(120)
    let x = new Float64Array(120)
    let y = new Float64Array(120)
    let i = 0
    let j = 0
    let k = 0
    let r = 0
    let s = 0
    let t = 0
    let w = 0.0
    while (read() < 255) {
        i = 0
        while (i < 120) {
            x[i] = 0.0
            y[i] = 0.0
            b[i] = (i+1)/120.0/2.0 + 4.0
            i = i+1
        }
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
                w = a[i*120+j]
                k = 0
                while (k < j) {
                    w = w - a[i*120+k]*a[k*120+j]
                    k = k+1
                }
                a[i*120+j] = w / a[j*120+j]
                j = j+1
            }
            j = i
            while (j < 120) {
                w = a[i*120+j]
                k = 0
                while (k < i) {
                    w = w - a[i*120+k]*a[k*120+j]
                    k = k+1
                }
                a[i*120+j] = w
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 120) {
            w = b[i]
            j = 0
            while (j < i) {
                w = w - a[i*120+j]*y[j]
                j = j+1
            }
            y[i] = w
            i = i+1
        }
        i = 119
        while (i >= 0) {
            w = y[i]
            j = i+1
            while (j < 120) {
                w = w - a[i*120+j]*x[j]
                j = j+1
            }
            x[i] = w / a[i*120+i]
            i = i-1
        }
        send(2)
        if (read() !== 3) process.exit(63)
        digest(x)
    }
}
main()
