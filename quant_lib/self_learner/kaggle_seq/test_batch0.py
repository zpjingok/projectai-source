import unittest
import numpy as np
import pandas as pd
import torch
from .dataset import channels,window,masked_view,WINDOWS,mirror
from .model import Encoder
from .pack import aggregate,validate,END
class Tests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(2)
        r=np.random.default_rng(3); c=100+np.cumsum(r.normal(0,.1,1000))
        self.f=pd.DataFrame(dict(open=c-.01,high=c+.2,low=c-.2,close=c,open_ts=np.arange(1000)*60+1400000000,close_ts=np.arange(1000)*60+1400000060,eval_mask=True))
    def test_truncate_and_perturb(self):
        a,am=channels(self.f); b,bm=channels(self.f.iloc[:800]); np.testing.assert_array_equal(a[:800],b)
        f=self.f.copy(); f.loc[800:,'close']*=2; z,_=channels(f); np.testing.assert_array_equal(a[:800],z[:800])
    def test_price_scale(self):
        f=self.f.copy(); f[['open','high','low','close']]*=5
        np.testing.assert_allclose(channels(self.f)[0],channels(f)[0],atol=1e-6)
    def test_mirror(self):
        a,mask=channels(self.f); b,bmask=channels(mirror(self.f)); np.testing.assert_array_equal(mask,bmask)
        b[:,[2,3]]=b[:,[3,2]]; np.testing.assert_allclose(abs(a),abs(b),atol=1e-6)
    def test_embedding_mirror(self):
        a,m=channels(self.f); b,bm=channels(mirror(self.f)); model=Encoder(a.shape[-1]).eval()
        with torch.no_grad():
            x=model(torch.tensor(a[-384:][None]),torch.tensor(m[-384:][None]))[1]
            y=model(torch.tensor(b[-384:][None]),torch.tensor(bm[-384:][None]))[1]
        torch.testing.assert_close(x,y,atol=1e-5,rtol=1e-5)
    def test_windows(self):
        x,m=channels(self.f)
        for length in WINDOWS:
            a,_=window(x,m,800,length); self.assertEqual(len(a),length); np.testing.assert_array_equal(a[-1],x[800])
    def test_mask(self):
        x,m=channels(self.f); a,am,h=masked_view(x,m,np.random.default_rng(1)); self.assertTrue((a[h]==0).all()); self.assertFalse(am[h].any())
    def test_encoder_future(self):
        torch.manual_seed(2); model=Encoder(33).eval(); x=torch.randn(2,128,33); m=torch.ones_like(x,dtype=torch.bool)
        with torch.no_grad():
            a=model(x,m)[2]; x[:,100:]+=100; b=model(x,m)[2]
        torch.testing.assert_close(a[:,:100],b[:,:100])
    def test_aggregate_and_boundary(self):
        a=aggregate(self.f,4); self.assertEqual(len(a),250); self.assertEqual(a.high.iloc[0],self.f.high.iloc[:4].max()); validate(a)
        a.loc[len(a)-1,'close_ts']=END
        with self.assertRaises(AssertionError): validate(a)
if __name__=='__main__':unittest.main()
