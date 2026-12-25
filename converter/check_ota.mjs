// No MQTT or radio. The real herdsman OTA session exchanges raw ZCL frames
// with a host build of the button receiver over stdin/stdout.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createInterface} from 'node:readline';
import {resolve} from 'node:path';
import {crc32} from 'node:zlib';
import {readFileSync} from 'node:fs';
import {createHash, createPublicKey, generateKeyPairSync, verify} from 'node:crypto';
import {pack} from '../firmware/ota/package.mjs';
import {Zcl} from 'zigbee-herdsman';
import {logger, setLogger} from 'zigbee-herdsman/dist/utils/logger.js';
import {getOtaIndex, getOtaFirmware, parseOtaImage, setOtaConfiguration, OtaSession}
    from 'zigbee-herdsman/dist/controller/helpers/ota.js';

setLogger({...logger, debug:()=>{}});
const [host, raw, directory, candidate, publicFile] = process.argv.slice(2);
assert(publicFile, 'Provide HOST_TEST_BINARY WIRED_IMAGE PACKAGE_DIR CANDIDATE PUBLIC_HEX');
setOtaConfiguration(resolve(directory), 'index.json');
const [meta] = await getOtaIndex({url:'index.json'});
assert.equal(meta.modelId,'TS004F-SB5');
assert.deepEqual(meta.manufacturerName,['ja5osu5g']);
const image = parseOtaImage(await getOtaFirmware(meta.url, meta.sha512));
const {manufacturerCode, imageType, fileVersion} = image.header;
const identity = {manufacturerCode, imageType, fileVersion};
assert.equal(manufacturerCode,4417);
assert.equal(imageType,47002);
const fromVersion=readFileSync(raw).readUInt32LE(2);
const target=readFileSync(candidate);
assert.equal(fileVersion,target.readUInt32LE(2));
assert(fileVersion>fromVersion);
assert.equal(meta.fileSize,image.raw.length);
for (const key of Object.keys(identity)) assert.equal(meta[key],identity[key]);
assert.deepEqual(image.elements.map(x=>x.tagId), [0xf001, 0]);
const fw=image.elements[1].data;
assert.equal(fw.readUInt32LE(24),fw.length);
assert.equal((crc32(fw.subarray(0,-4))^0xffffffff)>>>0,fw.readUInt32LE(fw.length-4));

// Verify the actual OTA uses the same key and bytes as the two linked builds.
const pub=Buffer.from(readFileSync(publicFile,'utf8').trim(),'hex');
const key=createPublicKey({key:{kty:'OKP',crv:'Ed25519',x:pub.toString('base64url')},format:'jwk'});
assert(target.includes(pub) && readFileSync(raw).includes(pub));
assert.equal(fw.length,Math.ceil(target.length/16)*16+4);
const expected=Buffer.alloc(fw.length-4,0xff);
target.copy(expected);
expected.writeUInt16LE(0x025d,6);
expected.writeUInt32LE(fw.length,24);
assert(expected.equals(fw.subarray(0,-4)));
assert(createHash('sha512').update(fw).digest().equals(image.raw.subarray(62,126)));
assert(verify(null,image.raw.subarray(0,126),key,image.raw.subarray(126,190)));
const wrong=generateKeyPairSync('ed25519').privateKey;
assert.throws(()=>pack(target,wrong),/Wrong board or signing key/);

const proc=spawn(host,[raw,resolve(directory,meta.url),'--frames'],{stdio:['pipe','pipe','inherit']});
const exit=once(proc,'exit');
const alarm=setTimeout(()=>proc.kill(),30000);
const waiters=new Map();
function wait(ep,cmd) {
    assert.equal(ep,1);
    const {promise,resolve}=Promise.withResolvers();
    waiters.set(cmd,resolve);
    return {promise,cancel:()=>waiters.delete(cmd)};
}
function reply(cluster,cmd,payload,options,seq) {
    const frame=Zcl.Frame.create(1,1,true,undefined,seq,cmd,cluster,payload,{});
    proc.stdin.write(frame.toBuffer().toString('hex')+'\n');
}
const endpoint={ID:1, commandResponse:reply};
let bytes=0, blocks=0, reset=false, result;
try {
    for await (const line of createInterface({input:proc.stdout})) {
        if (line==='RESET') { reset=true; break; }
        const b=Buffer.from(line,'hex');
        const frame=Zcl.Frame.fromBuffer(0x19,Zcl.Header.fromBuffer(b),b,{});
        const {command,payload,header}=frame;
        if (command.ID===1) {
            assert.equal(payload.fileVersion,fromVersion);
            assert.equal(payload.manufacturerCode,manufacturerCode);
            assert.equal(payload.imageType,imageType);
            assert(!result);
            const session=new OtaSession('fixture',endpoint,image,()=>{},
                {responseDelay:0,baseSize:50,requestTimeout:5000},wait);
            result=session.run(new AbortController().signal);
            reply('genOta','queryNextImageResponse',{status:0,...identity,imageSize:image.raw.length},
                  undefined,header.transactionSequenceNumber);
        } else {
            assert(waiters.has(command.ID));
            for (const key of Object.keys(identity)) assert.equal(payload[key],identity[key]);
            if (command.ID===3) {
                assert.equal(payload.fileOffset,bytes);
                assert.equal(payload.maximumDataSize,48);
                blocks++;
                bytes+=Math.min(48, image.raw.length-bytes);
                waiters.get(command.ID)(frame);
            } else {
                assert.equal(command.ID,6);
                waiters.get(command.ID)(frame);
                const end=await result;
                assert.equal(end.payload.status,0);
                assert.equal(bytes,image.raw.length);
                reply('genOta','upgradeEndResponse',{...identity,currentTime:0,upgradeTime:1},
                      undefined,header.transactionSequenceNumber);
            }
        }
    }
    assert.deepEqual(await exit,[0,null]);
    assert(reset);
    console.log('PASS herdsman OTA session,',blocks,'ZCL blocks,',bytes,'bytes and simulated reboot');
} finally {
    clearTimeout(alarm);
    if (proc.exitCode===null) proc.kill();
}
