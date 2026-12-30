"""Encode the project's distinct ChEMBL protein strings. Run with the WSL torch environment."""
from pathlib import Path
import argparse, hashlib, json, sys, time
import numpy as np
import torch, esm

MODEL='esm2_t6_8M_UR50D'
WEIGHTS='46f002a9870c9bdecd0ea887acb1f9a38a6b561e8f8bf8a6990b679b9d31b928'
WIDTH=320
LIMIT=1022
def sha(b):return hashlib.sha256(b).hexdigest()

@torch.inference_mode()
def main(folder):
    path=folder/(MODEL+'.pt')
    if sha(path.read_bytes())!=WEIGHTS:raise ValueError('ESM-2 权重摘要不匹配')
    with torch.serialization.safe_globals([argparse.Namespace]):
        checkpoint=torch.load(path,map_location='cpu',weights_only=True)
    model,alphabet=esm.pretrained.load_model_and_alphabet_core(MODEL,checkpoint)
    device='cuda' if torch.cuda.is_available() else 'cpu'
    model.eval().to(device)
    converter=alphabet.get_batch_converter()
    seqs=json.loads((folder/'inputs.json').read_text())
    (folder/'vocab.json').write_text(json.dumps(alphabet.all_toks))
    out=folder/'encoded'
    out.mkdir(exist_ok=True)
    start=time.monotonic()
    done=0
    batches=[]
    def flush(batch):
        if not batch:return
        name=sha(''.join(k for k,_ in batch).encode())
        dest=out/(name+'.npz')
        if dest.is_file():return
        windows=[]
        for k,seq in batch:
            for pos in range(0,len(seq),LIMIT):
                windows.append((k,seq[pos:pos+LIMIT]))
        tokens=[];vectors=[]
        for j in range(0,len(windows),2):
            chunk=windows[j:j+2]
            _,strings,ids=converter(chunk)
            outputs=model(ids.to(device),repr_layers=[6])['representations'][6].cpu()
            for i,s in enumerate(strings):
                residues=ids[i,1:len(s)+1].numpy().astype('u1')
                assert ''.join(alphabet.all_toks[t] for t in residues)==s
                tokens.append(residues)
                vectors.append(outputs[i,1:len(s)+1].numpy().astype('<f2'))
        if device=='cuda': torch.cuda.empty_cache()
        mat=np.concatenate(vectors)
        if not np.isfinite(mat).all():raise ValueError('nonfinite embedding')
        tmp=dest.with_suffix('.tmp')
        with tmp.open('wb') as f:
            np.savez(f,keys=np.asarray([k for k,_ in batch]),tokens=np.concatenate(tokens),residues=mat)
        tmp.replace(dest)
    for k,s in sorted(seqs.items(),key=lambda x:(len(x[1]),x[0])):
        if sha(s.encode())!=k:raise ValueError('sequence mismatch')
        if batches and (len(batches)>=128 or (sum(len(x) for _,x in batches)+len(s))>48000):
            flush(batches)
            done+=len(batches)
            print(device,done,len(seqs),round(time.monotonic()-start,1),flush=True)
            batches=[]
        batches.append((k,s))
    flush(batches)
    print('complete',len(seqs),flush=True)

if __name__=='__main__':main(Path(sys.argv[1]))
