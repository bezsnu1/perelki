"""Regression checks for saved cards and private sales. All fixtures are local."""
import subprocess
import unittest
from pathlib import Path

from scanner import sold7
from tests.test_sold_prices import AT, DATE, INDEX, vinted


def csv_row(ident, status="COMPLETED"):
    return dict(transaction_id=ident, sold_at=DATE, sold_pln="180.00", brand="Converse",
                sku="A12563C", size="37", condition="DS", quantity="1", status=status)


class LocalEvidence(unittest.TestCase):
    def stats(self, *rows):
        return sold7.private_stats([("vinted", x) for x in rows], INDEX, AT)

    def test_duplicates_and_returns_do_not_manufacture_confirmations(self):
        for rows in [(vinted(), csv_row(" 1 ")), (csv_row("1"), vinted())]:
            group, = self.stats(*rows)
            self.assertEqual((group["count"], group["account_count"]), (1, 1))
            self.assertFalse(group["reliable"])
        self.assertFalse(self.stats(vinted(), csv_row(" 1 ", "RETURNED")))
        self.assertFalse(self.stats(csv_row(" ")))
        self.assertFalse(self.stats(vinted(), dict(csv_row("1"), sold_pln="210")))

    def test_sources_are_distinct(self):
        for n in range(4):
            rows=[vinted(i) if i<=n else csv_row(str(i)) for i in range(1,4)]
            group, = self.stats(*rows)
            self.assertEqual(group["account_count"], n)
            self.assertTrue(group["reliable"])
            self.assertNotIn("transaction_id", group)

    def test_board_expiry_and_sources(self):
        html=(Path(__file__).resolve().parents[1]/"scanner/board7.html").read_text("utf8")
        code=html[html.index("const lifetime="):html.index("\n",html.index("const currentOffer="))]
        code+=html[html.index("const skuKey="):html.index("function limitHtml")]
        js="""
        const assert=require("node:assert/strict"),now=()=>1798249398,isRiskyDeal=()=>false,
            $=()=>({value:""}),r2=x=>Math.round(x*100)/100,buys=[],pays=d=>{const x=limitFor(d);return x?.q!=null&&x.net>=50&&x.gap>=0};
        const d={id:"test",sku:"AB-1234",brand:"adidas",sizes:["EU 42,5"],condition_grade:"DS",
            size_tier:"HOT",liquidity:60,stamp:now(),basis:{expires:now()+120,neg:.06,cost:100,fixed:110,caps:[]}};
        const order={sku:"AB1234",brand:d.brand,size:"42.5",last:now()-60,count:3,account_count:3,
            p25:200,sources:["vinted"],expires:now()+86400,reliable:true};
        let localSales={at:now(),domestic:[order]};
        """+code+"""
        indexSales();
        assert.equal(pays(d),true);
        assert.equal(limitFor(d).origin,"Zamówienia z konta");
        assert.equal(limitFor(d).net,60);
        for(const count of [0,1,2]){
          localSales.domestic=[{...order,account_count:count}];indexSales();
          assert.match(limitFor(d).origin,/CSV/);
        }
        localSales.domestic=[order];
        for(const at of [now()-86400,now()+121,0]){
          localSales.at=at;indexSales();assert.equal(variantFor(d),null);
        }
        localSales.at=now();
        for(const change of [{size:"43"},{sku:"AB1235"},{brand:"Nike"},{expires:now()},
             {last:now()-30*86400},{count:2},{last:now()+1},{p25:0},{reliable:false}]){
          localSales.domestic=[{...order,...change}];indexSales();
          assert.equal(pays(d),false);
        }
        localSales.domestic=[order];
        for(const stamp of [now()-21600,now()+121]){
          d.stamp=stamp;indexSales();
          assert.equal(currentOffer(d),false);assert.equal(pays(d),false);
          assert.equal(limitFor(d),null);assert.equal(variantFor(d).net,null);
          assert.equal(variantFor(d).orders.count,3);
        }
        d.stamp=now();d.basis.expires=now();indexSales();
        assert.equal(limitFor(d),null);assert.equal(variantFor(d).net,null);
        d.basis.expires=now()+3600;localSales=null;
        d.basis.caps=[{size:"EU 42,5",price:450,at:now()}];indexSales();
        assert.equal(limitFor(d).q,null);assert.equal(pays(d),false);
        assert.ok(limitFor(d).net>50);
        """
        subprocess.run(["node","-e",js],check=True)
