"""Every endpoint permutation with every port independently paused across owner replacement."""
from test_managed import Fixture,control,write,provision,frame
import itertools,json,unittest,csv
from pathlib import Path

def trial(order,chosen):
    case=unittest.TestCase()
    try:
        f=Fixture(case)
        cfg=provision(f.folder,[(6,2)]*3,18)
        ports=cfg['ports']
        p,_,x=f.start()
        first=f.instance
        expected=b''
        for i in range(3):
            data=bytes([i])*(i+1)
            case.assertEqual(write(x[i],'id',data),'sent')
            expected+=frame(i,data)
        case.assertEqual(control(x,ports[chosen],'pause')['phase'],'paused')
        p.kill()
        p.wait(timeout=3)
        cfg['order']=[ports[i]['module'] for i in order]
        Path(f.folder,'bindings.json').write_text(json.dumps(cfg))
        _,_,x=f.start()
        case.assertNotEqual(first,f.instance)
        for i in range(3):
            slot=x[order.index(i)]
            status=control(x,ports[i])
            case.assertEqual(status['used'],i+1)
            case.assertEqual(status['module'],ports[i]['module'])
            if i==chosen:
                case.assertEqual(write(slot,'new',b'n',2),'paused')
                continue
            case.assertEqual(write(slot,'id',bytes([i])*(i+1)),'sent')
            case.assertEqual(write(slot,'new',b'n'),'sent')
            expected+=frame(i,b'n')
        target=x[order.index(chosen)]
        case.assertEqual(control(x,ports[chosen],'resume',2)['generation'],3)
        case.assertEqual(write(target,'new',b'n',1),'stale')
        case.assertEqual(write(target,'new',b'n',3),'sent')
        expected+=frame(chosen,b'n')
        for i in range(3):
            case.assertEqual(write(x[order.index(i)],'over',b'z',3 if chosen==i else 1),'quota')
            case.assertEqual(control(x,ports[i])['used'],i+2)
        f.verify(expected)
        return ['-'.join(map(str,order)),chosen,len(expected),'pass']
    finally:
        case.doCleanups()

if __name__=='__main__':
    rows=[trial(order,i) for order in itertools.permutations(range(3)) for i in range(3)]
    with Path(__file__).with_suffix('.csv').open('w',newline='') as out:
        w=csv.writer(out)
        w.writerow(['endpoint_order','paused_channel','verified_wire_bytes','result'])
        w.writerows(rows)
