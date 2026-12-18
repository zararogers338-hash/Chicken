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
    let img = new Float64Array(192*128)
    let filtered = new Float64Array(192*128)
    let y1 = new Float64Array(192*128)
    let y2 = new Float64Array(192*128)
    let i = 0
    let j = 0
    let alpha = 0.0
    let k = 0.0
    let a1 = 0.0
    let a2 = 0.0
    let a3 = 0.0
    let a4 = 0.0
    let b1 = 0.0
    let b2 = 0.0
    let c1 = 0.0
    let c2 = 0.0
    let xm1 = 0.0
    let ym1 = 0.0
    let ym2 = 0.0
    let xp1 = 0.0
    let xp2 = 0.0
    let yp1 = 0.0
    let yp2 = 0.0
    while (read() < 255) {
        alpha = 0.25
        i = 0
        while (i < 192) {
            j = 0
            while (j < 128) {
                img[i*128+j] = Number((313*i+991*j)%65536)/65535.0
                j = j+1
            }
            i = i+1
        }
        send(1)
        if (read() !== 2) { process.exit(62) }
        k = (1.0-Math.exp(-alpha))*(1.0-Math.exp(-alpha))/(1.0+2.0*alpha*Math.exp(-alpha)-Math.exp(2.0*alpha))
        a1 = k
        a2 = k*Math.exp(-alpha)*(alpha-1.0)
        a3 = k*Math.exp(-alpha)*(alpha+1.0)
        a4 = -k*Math.exp(-2.0*alpha)
        b1 = Math.pow(2.0,-alpha)
        b2 = -Math.exp(-2.0*alpha)
        c1 = 1.0
        c2 = 1.0
        i = 0
        while (i < 192) {
            ym1 = 0.0
            ym2 = 0.0
            xm1 = 0.0
            j = 0
            while (j < 128) {
                y1[i*128+j] = a1*img[i*128+j] + a2*xm1 + b1*ym1 + b2*ym2
                xm1 = img[i*128+j]
                ym2 = ym1
                ym1 = y1[i*128+j]
                j = j+1
            }
            i = i+1
        }
        i = 0
        while (i < 192) {
            yp1 = 0.0
            yp2 = 0.0
            xp1 = 0.0
            xp2 = 0.0
            j = 127
            while (j >= 0) {
                y2[i*128+j] = a3*xp1 + a4*xp2 + b1*yp1 + b2*yp2
                xp2 = xp1
                xp1 = img[i*128+j]
                yp2 = yp1
                yp1 = y2[i*128+j]
                j = j-1
            }
            i = i+1
        }
        i = 0
        while (i < 192) {
            j = 0
            while (j < 128) {
                filtered[i*128+j] = c1*(y1[i*128+j]+y2[i*128+j])
                j = j+1
            }
            i = i+1
        }
        j = 0
        while (j < 128) {
            ym1 = 0.0
            ym2 = 0.0
            xm1 = 0.0
            i = 0
            while (i < 192) {
                y1[i*128+j] = a1*filtered[i*128+j] + a2*xm1 + b1*ym1 + b2*ym2
                xm1 = filtered[i*128+j]
                ym2 = ym1
                ym1 = y1[i*128+j]
                i = i+1
            }
            j = j+1
        }
        j = 0
        while (j < 128) {
            yp1 = 0.0
            yp2 = 0.0
            xp1 = 0.0
            xp2 = 0.0
            i = 191
            while (i >= 0) {
                y2[i*128+j] = a3*xp1 + a4*xp2 + b1*yp1 + b2*yp2
                xp2 = xp1
                xp1 = filtered[i*128+j]
                yp2 = yp1
                yp1 = y2[i*128+j]
                i = i-1
            }
            j = j+1
        }
        i = 0
        while (i < 192) {
            j = 0
            while (j < 128) {
                filtered[i*128+j] = c2*(y1[i*128+j]+y2[i*128+j])
                j = j+1
            }
            i = i+1
        }
        send(2)
        if (read() !== 3) { process.exit(63) }
        digest(filtered)
    }
}
main()
