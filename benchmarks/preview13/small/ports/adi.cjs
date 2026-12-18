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
    let u = new Float64Array(60*60)
    let v = new Float64Array(60*60)
    let p = new Float64Array(60*60)
    let q = new Float64Array(60*60)
    let i = 0
    let j = 0
    let t = 0
    let dx = 0.0
    let dy = 0.0
    let dt = 0.0
    let mul1 = 0.0
    let mul2 = 0.0
    let a = 0.0
    let b = 0.0
    let c = 0.0
    let d = 0.0
    let e = 0.0
    let f = 0.0
    while (read() < 255) {
        i = 0
        while (i < 60) {
            j = 0
            while (j < 60) {
                u[i*60+j] = Number(i+60-j)/60.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        dx = 1.0/60.0
        dy = 1.0/60.0
        dt = 1.0/40.0
        mul1 = 2.0 * dt / (dx*dx)
        mul2 = 1.0 * dt / (dy*dy)
        a = -mul1/2.0
        b = 1.0+mul1
        c = a
        d = -mul2/2.0
        e = 1.0+mul2
        f = d
        t = 1
        while (t < 41) {
            i = 1
            while (i < 59) {
                v[i] = 1.0
                p[i*60] = 0.0
                q[i*60] = v[i]
                j = 1
                while (j < 59) {
                    p[i*60+j] = -c / (a*p[i*60+j-1]+b)
                    q[i*60+j] = (-d*u[j*60+i-1]+(1.0+2.0*d)*u[j*60+i] - f*u[j*60+i+1] - a*q[i*60+j-1])/(a*p[i*60+j-1]+b)
                    j = j+1
                }
                v[59*60+i] = 1.0
                j = 58
                while (j >= 1) {
                    v[j*60+i] = p[i*60+j]*v[(j+1)*60+i] + q[i*60+j]
                    j = j-1
                }
                i = i+1
            }
            i = 1
            while (i < 59) {
                u[i*60] = 1.0
                p[i*60] = 0.0
                q[i*60] = u[i*60]
                j = 1
                while (j < 59) {
                    p[i*60+j] = -f / (d*p[i*60+j-1]+e)
                    q[i*60+j] = (-a*v[(i-1)*60+j]+(1.0+2.0*a)*v[i*60+j] - c*v[(i+1)*60+j] - d*q[i*60+j-1])/(d*p[i*60+j-1]+e)
                    j = j+1
                }
                u[i*60+59] = 1.0
                j = 58
                while (j >= 1) {
                    u[i*60+j] = p[i*60+j]*u[i*60+j+1] + q[i*60+j]
                    j = j-1
                }
                i = i+1
            }
            t = t+1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(u)
    }
}
main()
