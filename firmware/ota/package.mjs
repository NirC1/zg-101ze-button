/** Local-only key management and authenticated Zigbee OTA packaging (Node 22.15+). */
import {createHash, createPrivateKey, createPublicKey, generateKeyPairSync, sign, verify} from 'node:crypto';
import {mkdirSync, readFileSync, writeFileSync, statSync} from 'node:fs';
import {resolve, join, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {crc32} from 'node:zlib';

const manufacturerCode = 0x1141, imageType = 47002, modelId = 'TS004F-SB5';
const hash = bytes => createHash('sha512').update(bytes).digest();
const exclusive = {flag: 'wx', mode: 0o600};
const keyName = 'ota-private.pem';
const pubName = 'ota-public.hex';

function keygen(folder) {
    // No default or shared key. Refuse to replace even a partial key pair.
    mkdirSync(folder, {mode: 0o700});
    const {privateKey, publicKey} = generateKeyPairSync('ed25519');
    writeFileSync(join(folder, keyName), privateKey.export({format:'pem', type:'pkcs8'}), exclusive);
    writeFileSync(join(folder, pubName), Buffer.from(publicKey.export({format:'jwk'}).x, 'base64url').toString('hex')+'\n', exclusive);
}

export function pack(bin, privateKey) {
    assert.equal(privateKey.asymmetricKeyType, 'ed25519');
    const pub = Buffer.from(createPublicKey(privateKey).export({format:'jwk'}).x, 'base64url');
    assert(bin.length > 32000 && bin.length <= 0x34000 - 4);
    assert.equal(bin.readUInt16LE(0), 0x8058);
    assert.equal(bin.toString('latin1', 8, 12), 'KNLT');
    assert.equal(bin.readUInt32LE(24), bin.length);
    assert.notEqual(bin.readUInt16LE(6), 0x025d);
    assert.equal(bin.readUInt16LE(18), manufacturerCode);
    assert.equal(bin.readUInt16LE(20), imageType);
    assert.equal(bin.readUInt16LE(14), 0x88);
    assert(bin.readUInt16LE(12) > 0 && bin.readUInt16LE(12) * 16 <= 0x7700);
    const fileVersion = bin.readUInt32LE(2);
    assert(fileVersion > 0x11033015 && fileVersion < 0xffffffff);
    assert(bin.includes('ja5osu5g;TS004F-SB5;SC2u;M;\0') && bin.includes(pub),
        'Wrong board or signing key for this binary');
    for (const offset of [0x8008, 0x20008]) assert.notEqual(bin.toString('latin1', offset, offset+4), 'KNLT');

    const payload = Buffer.alloc(Math.ceil(bin.length / 16) * 16 + 4, 0xff);
    assert(payload.length <= 0x34000);
    bin.copy(payload);
    payload.writeUInt16LE(0x025d, 6);
    payload.writeUInt32LE(payload.length, 24);
    payload.writeUInt32LE((crc32(payload.subarray(0,-4)) ^ 0xffffffff) >>> 0, payload.length-4);

    // ZCL header, manufacturer-specific manifest, upgrade image subelement.
    const pre = Buffer.alloc(196);
    pre.writeUInt32LE(0x0beef11e, 0);
    pre.writeUInt16LE(0x0100, 4);
    pre.writeUInt16LE(56, 6);
    pre.writeUInt16LE(manufacturerCode, 10);
    pre.writeUInt16LE(imageType, 12);
    pre.writeUInt32LE(fileVersion, 14);
    pre.writeUInt16LE(2, 18);
    pre.write('ZG-101ZE/SB5/v1', 20);
    pre.writeUInt32LE(pre.length + payload.length, 52);
    pre.writeUInt16LE(0xf001, 56);
    pre.writeUInt32LE(128, 58);
    hash(payload).copy(pre, 62);
    const message = pre.subarray(0, 126);
    const signature = sign(null, message, privateKey);
    assert(verify(null, message, createPublicKey(privateKey), signature));
    signature.copy(pre, 126);
    pre.writeUInt32LE(payload.length, 192);
    const image = Buffer.concat([pre, payload]);
    const url = 'sb5-' + fileVersion.toString(16) + '.ota';
    const index = [{url, manufacturerCode, imageType, fileVersion, fileSize:image.length,
        modelId, manufacturerName:['ja5osu5g'], sha512: hash(image).toString('hex')}];
    return {image, index};
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
    const [action, keys, file, out] = process.argv.slice(2);
    if (action === 'keygen' && keys && !file) {
        const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
        assert(!resolve(keys).startsWith(root+'/'), 'Use a key directory outside the repository');
        keygen(keys);
    } else if (action === 'sign' && keys && file && out) {
        const path = join(keys, keyName);
        assert.equal(statSync(path).mode & 0o077, 0, 'Restrict key permissions to owner only');
        const key = createPrivateKey(readFileSync(path));
        const {image, index} = pack(readFileSync(file), key);
        mkdirSync(out, {mode:0o700});
        writeFileSync(join(out,index[0].url), image, exclusive);
        writeFileSync(join(out,'index.json'), JSON.stringify(index,null,2)+'\n', exclusive);
        console.log(index[0].url, image.length, 'bytes');
    } else {
        throw Error('Use keygen NEW_PRIVATE_DIR or sign PRIVATE_DIR RAW_BIN NEW_OUTPUT_DIR');
    }
}
