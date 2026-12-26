import json
import unittest
from codex_fleet.qoder_cn import Result


def message(text="ok"):
    return {"type":"result","subtype":"success","result":text,"is_error":False,
            "permission_denials":[],"modelUsage":{"kmodel_latest":{"credits":.05}}}


class Receipts(unittest.TestCase):
    def evaluate(self,obj,code=0,err=b""):
        parser=Result("Kimi-K3.1-Pro")
        raw=obj if isinstance(obj,str) else json.dumps(obj,ensure_ascii=False)
        for line in raw.splitlines(keepends=True):
            parser.feed(line)
        parser.note_stderr(err)
        return parser.finish(code)

    def test_explicit_model_and_credits(self):
        for key in ("kmodel_latest","Kimi-K3.1-Pro"):
            obj=message()
            obj["modelUsage"]={key:{"credits":0}}
            result=self.evaluate(obj)
            self.assertEqual((result["status"],result["usage"]["credits"]),("completed",0))
        for value in ({},None,{"dfmodel":{}},{"dfmodel":{},"kmodel_latest":{}},{"kmodel_latest":[] }):
            result=self.evaluate(dict(message(),modelUsage=value))
            self.assertEqual(result["status"],"failed")
            self.assertFalse(result["answer"])

    def test_strict_result_types(self):
        for key,value in (("is_error",0),("result",False),("result"," \n\t"),("subtype","error"),
                          ("type","partial"),("permission_denials",[{"path":"never disclose"}])):
            record=self.evaluate(dict(message(),**{key:value}))
            self.assertEqual(record["status"],"failed")
            self.assertNotIn("never disclose",str(record))
        for raw in ("", "{}",'{"type":"result","type":"result"}',
                    json.dumps(message())+json.dumps(message()),'{ "type":"result","cost": NaN }'):
            self.assertEqual(self.evaluate(raw)["status"],"failed")

    def test_chinese_english_and_nested_limits(self):
        for value in ("429","请求过于频繁","额度不足","额度耗尽","Too many requests","quota exceeded for model"):
            for kind in ("code","message"):
                obj={"type":"error","error":{kind:value}}
                self.assertEqual(self.evaluate(obj)["status"],"limited")
            self.assertEqual(self.evaluate(message(value))["status"],"completed")
        self.assertEqual(self.evaluate("",1,b"HTTP 429")["status"],"limited")

    def test_untrusted_counters_and_truncation(self):
        for v in (True,-1,1.1,10**50,"7"):
            item=message()
            item["modelUsage"]["kmodel_latest"]["inputTokens"]=v
            self.assertEqual(self.evaluate(item)["reason"],"invalid_usage")
        for v in (True, -1,1e20):
            item=message()
            item["modelUsage"]["kmodel_latest"]["credits"]=v
            self.assertEqual(self.evaluate(item)["reason"],"invalid_usage")
        self.assertEqual(self.evaluate(message("x"*(1024**2+5)))["status"],"failed")
        self.assertEqual(self.evaluate("x"*(2*1024**2+1))["reason"],"response_over_limit")
