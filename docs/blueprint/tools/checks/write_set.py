"""Enforce the frozen blueprint manifest and the repository write boundary."""

import base64
import csv
import io
import subprocess
import zlib
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path

TITLE = "Blueprint write set"
BASE = "ce60841c614732531770409d53d214b48e085335"
DOCUMENTS = (
    "2-business-rules-and-security", "3-target-design",
    "4-requirements-and-acceptance", "5-implementation-plan",
)
CSV = (
    "2-cbom", "2-business-rules", "2-dependency-crypto", "2-findings", "2-coverage",
    "3-replacement-map", "3-limit-checks", "3-external-interfaces", "3-gap-analysis", "3-change-footprint",
    "4-traceability", "4-parity", "4-tests",
    "5-scope-census", "5-sizing", "5-backlog", "5-footprint-allocation", "5-schedule-basis",
    "5-schedule-assumptions",
)
MERMAID = (
    "2-crypto-context", "3-target-architecture", "3-certificate-signing-chain",
    "3-dataflow-tokens-assertions", "3-dataflow-credentials-keys", "3-dataflow-transport", "5-phase-sequence",
)
VEGA = (
    "2-assets-by-class", "2-prod-risk-by-domain", "3-agility-scores",
    "5-milestone-sequence", "5-milestone-finish", "5-person-hours",
)
MANIFEST = (
    {f"{name}.{ext}" for name in DOCUMENTS for ext in ("md", "pdf")}
    | {"5-run-summary.txt", "data/2-cbom.json"}
    | {f"data/{name}.csv" for name in CSV}
    | {f"charts/{name}.{ext}" for name in MERMAID for ext in ("mmd", "svg")}
    | {f"charts/{name}.{ext}" for name in VEGA for ext in ("vl.json", "svg")}
)


# Frozen reference: 3c6538b21b0f74323cfabadf9c91bd63aa496e67 (identical at 5aa709d024).
# The CBOM snapshot projects asset rows to ID and class only. Each owner string
# gives one class code per consecutive ID suffix, with a dot for an absent ID.
ASSET_CLASSES = {
    "W": "CLASSICAL-WEAK", "K": "Q-VULN-KX", "S": "Q-VULN-SIG", "R": "Q-RESIZE",
    "P": "PQC-PRESENT", "A": "Q-SAFE", "U": "UNKNOWN",
}
FROZEN_ASSETS = (
    ("CON", 74, (
        "W....WWWWWUAARRAUUARRARRUUUUUUUUUUUUUWW.......................................UUUUWUUUWU"
        "UAUUWUUUUSASAUUAAUUUSUUUUUUUASSKKUSUUUUUUSSSUAAAAUU...UUUS"
    )),
    ("DOC", 1, (
        "UUUUU....U..UUUU"
    )),
    ("GOV", 1, (
        "U...........................UUUSUUUUKKKKKKKKKKKKUPUUUUUUUWRAWUUUU"
    )),
    ("IAM", 3656, (
        "UUUUUUUUUUUUUUUUUWUUWWUUWWUUWWUUWWUUWWUUWWUUWSUUSUUUUUUUSUUUUUUUUUUUUUUUUUSUKSUKWUUWWUUW"
        "UWUUUUUUUUUUUUWKKUUUUUUUUUUUUUUUAUUUUAUUUUUUUAAASSSUUUSSAAAAUUUUSSUSSSUSUUUUUURRARRAUURR"
        "AAAARRARRARRAPPPPPPSSRASSSURAUAAUUUUUUSSSSUURSUUUUUAUUUURAAAAAURUUURAUAURRRRAAUUUAUAAKSK"
        "WSSWUUUUUUUUSSSSSSUUARRAAAURARKKKKRRPPPPPPUPPPURAUUUSUSSSSWSUSSSSSSSSSSSSASSASAAAASSRSSS"
        "SSSSSSSSSSSSSWWWSRASSWSSUSSUKUASASSSSAAAAASSSSUUSUUUSPPPSSUUUUUKUUKKKRUUURUUUKKKKUUUUUUU"
        "UUUUUUUUAAAAAUAAAAUUUSSSSSSSUKKKRUKWWSAAUUURUUAAAAAARRUSUSUUUUKKKKKKUUKUUUUUUUUURUUUKKKK"
        "UUUUUUUUUUUUUUUUUKUUSAAAKKKKRAUAAWSUURAUWUUUUUUUSUUUSSSUUUUUUKURUUURUUUKKKKUUUUUUUUUUUUU"
        "UURUUUKKUSSSSSSSSSSSSUKKKRUKAWUAUUUUUUURUUSUUUUUUUUUUUUUUUUUUUUUUUUUUUWARRAUWUUUUWWWUUUU"
        "WWWWUUAUAUU............................................................................."
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        ".......................................................................................U"
        "RARURARUUUUSUSSSASWWWSUKWWSWWWWWWRRAWRUWWWWRWWKRKRURUUWWSUSUUSURAAURAAAUUSUURSKAAUUUSUUU"
        "UUUUURUUUUURRRRAARUSUUUAUAUUUUUURUUUURUSUUAWUUUUUUUUUUUURRRRAAUUAUSSSSSSKKKKKKKKKKKKSSSS"
        "SSSAAAAAAAAAUUUUUUUUUUUUUUUUUUUUUUAAAASSSUUUSWPPPUUUAUUUUAUUUURRKKKSSSSUUKUUUUUUUUUUARRA"
        "AAAUUUUUUAAAUUUUAUUARRUSKKKKKKKUSSSSSSSSSSSSSSAPPPPPPPPPKUUSUUUUUUUUUUUUUUUUUUUPPPUUUUPP"
        "PUUUSSSSUUUSAAUAUASUSRAAUUAUUUUUAUUUSSSUUUUUSUSUASUUUURURUAAUUUUUUUUAAAUSSSUUUUUAAUUAUUU"
        "UUUUUUUUUUUUUUUUUUUUUUUUSSSAAUSSSUUUSSSUUUUAUUUUUUUAAAAUAUUUUUUURAAUUUUUUUUUUUUUUUUUUUUU"
        "UUUUUUUUUAUUAUUAUUUUUUAUUUUUUUUUUAAUUARUSUUUUUUUUUUUAUURAAKKKKUUUSSSSSAAAUUUUUURRRRAAAAA"
        "ASSSSSAAAUUUUUUUKSSUPKSUUUSUUUAUUUUUUUUUUAUUUUUUAUUUUUUUUUUUUUAWWWSSAUSASSSSSSSSUSSSUSSS"
        "SUSSSSSSSSSSSSSKAKKAAKUSUSSSSSSSUUSSUUUUUUPPPUUUUUUUUSUSUSSSSUUPPPPPPSUSUUUU"
    )),
    ("IDA", 85, (
        "U................................................UUUUUUUUUUUUUUUUUUUUURKSUSSRAKUUUAUUUUA"
        "UUUUUUUUUU"
    )),
    ("OPR", 190, (
        "UAUUUUUUUUUUUUUUUSUUUUUUUUUUUUUUSUSSUURAKKUUUAASSURASSSUSSUSSUURKKUAURAASSUURKKUUAAASS"
    )),
    ("PER", 1, (
        "ASSSSUUU...........................................................................UUUUU"
        "SSSSUUUUUUUUAUAUUUUUUUSSUSWSSSUURURUARRRRRUUAUAUURUR"
    )),
    ("RUN", 1, (
        "UUUUUUU................................................................................."
        "........................................................................................"
        "........................................................................................"
        ".....................................................UUUUUUUUUUUUUUUUUUUUUUUUAUUUUUUUUUU"
        "UUUUUUUUUUUUUUUUUUUUUUUUUUUUUPPKPKKKKUUAUUUUUUUUPPKPKUUUUUUUUUUUUUUUUUUUUUUUUUPKKKKKPPKK"
        "URUUUUUUUUUUUUUUUUUUUUKSUAAUAAUSUKRURASUSUUUWUUSUUUUU"
    )),
    ("TSA", 1, (
        "R......................................................................................."
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "........................................................................................"
        "..................RURAKKKKUUUUUUSUUUUUUUUUUUUUUUUUUUUUUUWUSSSSSUKSSSSUUUUUUUUSSSSAAASSSA"
        "AAAASUASASAAAASUSSSASUWUUUUAUUUAUKUSSSUUUUSSAAKSKRSKSKRSKSKRSKSKRSKSKASKSKASKSKRSKSKRSUA"
        "USSSSSSSSSSUSSSSSSUSSSSSUUUSUUUUUASUUSSSSSUUUUURURSSUURSSUUAUAUAAASSSSSSSSUUUUUUUUSUUUUU"
        "SSSKKKKWKKKKKKKKKKKKUSSSSSSUUAAPPPPPPSSWSKSUSUUUUSKKKAASPPPPPPUUUSAASUSSUSWARSRAAAAASSSR"
        "RASAASSUAAAAAAAASSSSSSSUSUUAUUUUSSSSUUUUAAAASUUSSUSSARKSSAURAAURUUKUUUKUUSSUUSSSSSUAUURA"
        "USSSUUASUSUSSSSSSUSSSUUUAASSSSUSSSUUUSSSUUSSSSSSSASSSSSSUUUSUSSSAUSSSSKRSSSSUSSSSSSSSSUK"
        "RRARRASRSURUAURURSAUSSUUUKUUSRSURUAURURUAUSSUUURKUUUAUUSUSSSSSSSSUUUUUUUUUUSSSSUURAUURAS"
        "UKUUAASSUUSUUUUSSUUUUUUUUUUUUURAAUUUUAUSSSUUUSUSUUWWSWSUSUSUUASUWSUSUWWWWWRAASUSRARUUUUU"
        "RSARSARSARASUKURRARSURUSSUUUAAUSUSSSARURASSKSAUSUKUARAURASSKKAARUSURSSUSRRARUSRRUSRRAUSR"
        "RAUSRRRAUSRARAAUSRRASSAARUSRSSSKAAUAURSUSUUUUKUSRUUSURUUSSSSSSUUUSAUSUSSSSUKKUSUUSUUUUUA"
        "SUAUUUUAUUUAUAUUSUUUUUUKSUSUWUUUPPPSUUUSSSSSSSSSSSWSSUUUUUUURSUKUUUKUUUUUUUUUUUUUUSUSUSU"
        "UUSUSUSUKUKUSUUUUKUUUAASUSUSUKUKUKUKUAAAAAAUSUKUSUSAAUUUUSUSUSUUUSSSSSUKUSSSUAAAUUUUUUUS"
        "SSUAAAUUUUWUUWUUWUSSUUUUUUUUURAAUUUSUUUUUUUUUUKUUUUUUUUUUAUUSSSUSSSSSSUUUUUUUUUUARRRARRR"
        "UUUUUUAUUSUUASSUUUUUUUSSSSUUUUAAAASSSSSSSSSUUUUUUUUUUURRUUUUUUUUUUUUUUUSUSAUUSSSSSSSUUSU"
        "USUAAUSSSUUASSASSUUSUASUUUUSSSSUUAUAUSASAUUUUUSUASAUSSSSUUSUUSUUUSSSUSUSUUUUSUUUURUUUURA"
        "ARAAUAUAARARRAASRSUSUUUSUUUSUUUUUUUUUUUUUSSSSSSUSSSUUUSSSSSUUUUUUSSSSUUSSUUSSSAUUUUUUAAA"
        "USUSUUUSUUUSUUUAUSUASSSUSUSAUURUUSURSAUSSKRUUSUUSSUSUSSUUUUUUUSSSKRRUSUUAUUURUURUUUUSSUU"
        "UUUUUSUURUSSUUUURUUSUUUUUUUUUUUUUUUUUUSUUUUUUUUUUUUUUUUUUSUUSUUSUUUKUSRUSSUAUSUSSUSUUUUK"
        "WSKWWWRUURRWWSUUUUUUUURKSAUSUKUAAURASSAUUKSAAAURASSUUSAAUAURSUSUUUSUUSUSUSURAUSAAUKURASU"
        "SUUWSUWSUWUUUUSSUUUUUUURRRWWWWUUUUURRWWWUUUUUUUUUUUUPUPUUSU"
    )),
)

# ID sets only: prefix, suffix width, upper bound, and gaps in 1..upper bound.
FROZEN_BACKLOG = {
    "work item": ("WI", 3, 497, (414, 416, 427, 478, 483, 484, 485)),
    "exception": ("EXC", 2, 324, (41, 89, 125, 154)),
}
FROZEN_REQUIREMENTS = {f"FR-{number:02d}" for number in range(1, 63)}

# Exact file bytes are guarded by SHA-256. For key-level diagnostics, keep the
# original Git blobs compressed with zlib and encoded with RFC 1924 Base85.
FROZEN_EXACT = {
    "data/5-footprint-allocation.csv": (
        ("path", "work_item_id"),
        "e0655ab16280e7617f061a83a8b7bfe7af8a7b103f7e3eb80339a4bd4b4e45e7",
        (
            b"c-q~4-Ba7h()a!ISGaPsH#o)y2RM7h0@;v-4F~6Jw(6-<Tf!bdi7fe%WC;7$zx^?v(u^$GhOlqdsj~rOt9z!"
            b"Wr$2u^y^r!cG26*SRAlMSA}a599<%)0UvVksf5o$%X*OSEsYuJ6#eGzW|9KL{&YP<|TV#cp{i}C;TZ+6_-iz"
            b"Mni%D-P@-n`Sr%@?-i#)rH6VZ!{-eP%^#Kpas^`dmv%a>^x&&3Y>rC7%4T`yXe_gNm7PxR-7fG;eTi$#`~y("
            b"kyG2a&^f0*yV9-e&n!^r8iP`2&32J$#_JkG=`#&G>ylF#Zr{DShemK8n-cB1_`w6HuFH%e#A``u~<uLf_t-C"
            b"NX@7*bwPmoC4)3(UH)*XW}+mCMA8_H}O=ISuXlF(exXBG)qhIy)54Lu5wX`{6X}}d|BYbQ{b$i4~cZP$YOZI"
            b"^j=KA6+icK@l{OW8T}IVJv}74SCn}Se+E*4rTCVpEuy(lTuh@h&C1@5S)jLXcA{CdfDI`I@MJQW0*!+rpAP2"
            b"0{orf#5Dl{YZUE#@lPvl+&`-mUshABul;z@tmf@FWoXkZ27C*D|<-ET;8t<GRU+!Fe=#T#=&323cT#F)0kYO"
            b"NiA@ctD?26V9cBsszSwg(u0T&BJIBjxN6ur3Ym02%JlHP~UpRXppB7@Zgj&fW!VOHqoi5{oVCBO--Q6b6_gr"
            b"~s8vX`ppJ;oqTOI+s&_wf$5tC!_+OX75~#GN`}!AA=2<GXvH9A1l?$=u@Rn-xdNfBSrkyLV(37tfbj-7_iiM"
            b"2bjYHGo3@@)jTp@UZC3;+*6P{*XjZBDc>8tj;|i$_2|QuFmB5b5}m&86F-ujVxDuiZ<nblE#zC#e{bFeKdvB"
            b"^VEj_2_7@zK3gCeQPP90y~&oTUItb&sUv`9t+kx2&47G5y^Ze%=ciX;s=Zp#sJ_YZ<%On~WEpfAtaVOGPV1o"
            b"^t^4G&eXZ@1Yzq8eon7{d_%4-_O$UJ91iC0fiI$YZniQpoX1(mT2gheQ#}8ajj`3KPs142cin|ETWjx2%7VB"
            b"#fd!??#{6A%!6qW|r3vKc-sJ|!TL6by_g<MAE5=GilzOcvhxWsb+Pv$wSV4=6avIJY%^F@>w_`6fFNV2E7S2"
            b"^wll;aiZEn6_X!V4<Mq5g)yAGn%{1sqFwC9Dr@Bdy9@6a_riH><;^cbY%Z5it_KLdWfGQO9*$F#G5@3-$+`f"
            b"*Ic7Bn?uKXF~Iasyw=jP_*SEpcjClKVf0uZ~b|c!rI_F_3Hlbv$OQCi{bvLe=!^%{rB~*`EWcAoxdymFiFva"
            b"z5LA@S8AP#wuLJSU%pkI%-0j4t?tcJF-;<MbNI-QO0XGj(6qYEa!1-MZkU3tGV_~!Y65>d<_G^6{`+^3hN2B"
            b"$SET$JbtUZKQeTMEWu7A^in#&|t9jJS5ts(q5{wS`BR#D-`wJibOMdjP;a|hOx8I9dvj#jB#S|90r9@e4UsH"
            b"bg1r=8BKvcJW;?`k*wII&3nP6iLRaJ`nttBsH(R_gu{2rKZY0*5w<G0C^`ftBj-W1@ch<TH+nup|<@pplREz"
            b"$xuYjBc*u8q>Nm3Ur@ySPxMPm`ghShLtNClYS^IE_(Mir%uo3z4k@@KMQJg0Fl8cd>plpJxROji;Kh=RB)wZ"
            b"8TwlQ`>^unk=hl759CT>EU1d+dj#j4SvBB{X9z(-s=Ap!rf=~@t1Qvtl;_LN&n^3C3^$Pp}NWD#bA-m-+rGb"
            b"`2C}I`#abF`5nK1|Lw?K{Nn_ch+ctTqs)KtT}+o`7opGVQjo({3@c-;t=ygF<pm;q%Uh%M;K-)cU5#JSf`G%"
            b"C%;6Q^M5^hXMvLesPSCfk2?IY*u^M^#QncVL2B79}3L8$aeBw&-r;p}tNR)q7Ce9aebG$6?Qy}0LG)tB$=S$"
            b"e`8T)GNZo|87;*@r9m4UtM71Z_F86K=+=l<yi{2@Aux5D+DfHf5+QUN#<ZNnHJu*6&Q!d!(9)k&1+6}Qli@}"
            b"Vohp$cFs_r>-K;6p~$@@QIippyKJY;a;;N6ze(6bViJXgE~V@4p?oyK?p&|G|XlGdR7^;;GU27CTco0Cbc!x"
            b"%NKryYO=&$`j%j7rw_Yeg@8l`$2bIGR6lMSwjg@Cp$*FCeP+>#A=a5CFsDpIaIYE9Y0^-jSF9mW<>t924D1_"
            b"^RyIqdE{QyL2Y1dRE^G`3c8YJRp-*uWQ73R9-aX;MvQ;_G&xfoFbU6kpjt3~6b#)`oT+)IU<D|$Zx~ivr-Mp"
            b"h<S^%dT=v-AS-uX=o6PcCjPM(6Z={(IYPJykZ6>&+M0W#yLjS3qwXkT`$aK;im`f24nM`xo(OTy`zThr+SUY"
            b"HDt@(7JHbFM6-9S?ckJyjp>Zn<l7+EpLMtOVcgkV_S+}9k!|Dj9;gK~1KY}u<>bTLI?D>fZ6<|gBQB!kYC7P"
            b"<k@swkfpQtnW*&jtDw6%`PrJ$NzaGw(!-(#eq|)*~hw`(qhC2<bl^XLan|67B$%F}2j4v3Q9^OMp=o0)e<bu"
            b"mbnw_`}k`$70GYS>LIR0`d^?iit{!gLGgQe4PX%Xq0?KyTxL495z?Lk!KaNh+-rk-0WhJp`1>I^wcO3sjN&Z"
            b"yCP*lU3tqwnJU+l<9@LaQ#=r^>ctc~^3)t81TL<Cnm^bkxA$xqV&pPfSe7t5NzR+2<POv5_wz!f6b!F&H+V~"
            b"pI$ceu6tR!+hhz2qmLd$Lg^^fk3Aq=mG1-YqkH2M6x8m@O{fB2GhW1+IxmDKT^eVeTx<S?X7}P3XIwEy3d3p"
            b"X08e(^p6vhCf$t<ZaKrR=k|E;j46>2b^Kx_Ko0DQ^eD_Yq>><U)TWnD$H?+3P7{2+9l0sb35f=TcMKEI|)UY"
            b"9H9M0>cxH?b9D<?uo*Dn(S1x5&C^4wg9TBdl>aJAplmf#TxDxjYDF!|fslEi|U+$BIzN0+F)!@yl;+F%g^=m"
            b"7Rk1*{Rza?$bFc>bGy&GW6$o_sDXIPq11@UXfYAm~9Ar*An+p@id1G%;Bo2Si11r`)uan1}lLupJoh+mArff"
            b"QU+fi#o*(Yvuou+uQpjt_FcZTKaCf7m4iCC6**m!HTqCKEjG9)N-SzM1txX7N*<5ak;g`shvVQ?dPS^p0Q$p"
            b"me>8sQ$WM8{oZl?+m^NsBgW-y5)r<<6C7hPPx*Aw3`1k)UW6<@jN&g0<|7NM@!w|`o&sF6l5x&=>=4=g_D}C"
            b"Pfrnf1oWsieO>`di2+Abt6lfLzvr2^i%fmC=IaaP!2#9H8KRTWp(vX`ZB41g7;jqDti`=I2NAb(;0;@mY@{L"
            b"&1T{2^0tHZ!sdO$MCJ8sg`-vrBr)x_pT1=(eKfY>wl+vQ*vJspR*YxKUCECq7H>h@z^fMG5?+0CTJoL$-t66"
            b">@n`*Eqy*{a(?^wmi)fS>wfm6eWo$`?YK11oy#jIm;?kdw0k+1FG?%D52uo2z2*qCg!tjI=F=Y^O%dnQR|e~"
            b"EWQ&(iI+%$S0UXLND~r*e~!wiFUv#Zv&;s5$vnG3Nh-v2NhU#dLxrD)<DZr86_yo%7m@KF#CLctsb;+hMF-|"
            b"j^rwvcg-h11;p~8_{ae@<0q>*bHp<hj&J}wK>ewh#E*DAkT`6twwDCxGp!-xj#8UwlS({CpP?*=<H#jp7psV"
            b"{-T2&ONy|Yxs^_6NsZ$kQ<t7%iovOyNlrUU-ez>NdJY5&Y=VYBXqC(br*QzvEzB+LQOu?c_T*=3dFhH^8{;*"
            b")J{MVjIqmX$4TZv|Tiv$y~f3Q7g?0R`(?=>{1>R-%lboN>L%%sN=+bB+V+&ETkXBg#!Cix?Nn7BW-JzCM<Nb"
            b"JP|21Z8gq>tV$vSLz{42#iNAv$yl8oZeFegl|9eF8CfJm6BJ&C?*G;#5Z|_o~PB0KrhPYZLSB3S7DIgR}K-{"
            b"zC@EFPS;OwSwzyj1n>IzY~oY+#Q8mZF4ZoBiMh2T@H6J<-DujogJ4=yst{Cr;Ap0$$5kQ9Qt`;ye^1GI)k`1"
            b"?x|;6<BAW7@>oFE~2|Pu}#geZf6bR$4`t#1!ETB{>Kq-5e@?f;^Md8W8FDDzOp2^nprk8PVoJglr98z@4IzJ"
            b"O{4asM1cE~$bg>v&s+->gH`u38T53J3}r<2K*XJ__<JEQx9q&)rYu;3JiDI;e|e+tA-WRXm5)AqN%X<k;t={"
            b"?KR@HvLoX0b=e^?hm~qUlsDO6(B&ajYHfuPA`<C6C=Ir!^@$<)=Gmi~mhMBu~;W0<DD}kWg1g|1pmiy0k)y6"
            b"@1_RyV1{Xc8h{-ae+5Gt$c>20xv(j{8^X+BARn^X0d&NLx1jj%~Gc4*s{<uk&ns%F#6nJur1JBaTPVW<ZjUI"
            b"^)PqTcI*80PId~pdW~|=p3#P{h3SSHN||rR`CXQd;+eLFfS7yJfX7`-s4rZH7R;oFI9nE20E}tQnfxMnERU%"
            b"UyE{Ml<^g{Vb|gJ!`RoJyN^w=~#~U6v=3gyMltfcZ<9@eNrR+O#ej>2p(onLK87hEwmONn?$7mq=4Kj+R7#9"
            b"3k3x?H`@{2byI8HD>yh8m@cX5Fp5?^DcCdX_oRY{{SQ7fNP&V|m9n-=8FSzmo^*R~gFX;m0y*IKGAv<hAn#~"
            b"UyqtH|Y-zuv2G>zsw}L%Bg}y^T0pvZf@;SCF%b27QJNJZQ&eC2gh{G%++zzmao^CUXqlDLo2o%>{-i;$r^FS"
            b"YJ_=X^x;iTb=@}>V@g_Y`-Rcn|!(jh4NJM;jH)m{Az+7Q_DmJq@>0%$p=r}h*hYBM^?bOm%Z1TtJ`={4EJ|O"
            b"b}Pf~VPkBGBJ_qd3SmrrRS-?J>9Xj(M#k#Z#Ye$K!4=skB*5Vf&fxecu15lta2VdzO0N?mcqWz`q{<iT_C^c"
            b"THCAU-@AiglbPf~nZndeEu<zhDJGK8zJJm5fpu#vSVgn?vaq5^OIz|vGQvA_OuN^pWYtHrVW9#Vp5{Pu-^RL"
            b"%<+8ReIg9zq;SZ0$QI&gNNp}<HvubbSkTinQlX13`R8KG+`wl~4X70TqtF}uQSGIUn~sVcBg4J|wjSHwLruV"
            b"$AU5SVlukIOv!kUtfw&p@(Ov7KveJo@}1%0`qVuSnAOR&2i4w9%0!t3JBA<J;;~*fPTn=FJ!EfUj0y6x>2j;"
            b";lN6Imb(gKQi5hH8ImDua+_8u!cp9kswu`FAHH*7{>no!7O`Bu?3>2FnN+Ko=&CaoW>TaMWwyji<rdFRY(C+"
            b"{qgtHa|Mhvm35yQG!2LW*~}if3qhrRC&!Zu<M8z;?gE!kGy@5j4S5fOsx0VsLa?J-F_TJvkj$b*W0D$31GUM"
            b"|#j`p6LjHJhdVF=l_-&V@T+J@-?eFfKpB^*k`#wug^KE(xT*$Pthu=S;Wto&wUZTKqZ@Gq3!#(7ulx>*t5~`"
            b"CPr&h7bBFk#U&`fK<SlWO40!y`fG*(L$EK@a=E7ZGO>4=k=dk64O2If3VC}UJ{J@NUY7vkNnS%}J6aZshqkq"
            b"IO2#VK}La1(-IozddBKN-U%h_#XP*+A!3#N5z>5qP3m7s%)&COw<wuogQcf*4rVW%fh{o>GvunHIOLp0`iRT"
            b"w5hZHAUkAs@!P>Oj%J!3;$MhL8E-G&2id#8{jBAM2wDn#ZND^qt)|JbMzxOCL}9>H2z}+Ax^4^o2VeiMCuY_"
            b"64DZVU%(E<28tp!O~wPdQu_Qg{ne0A@UW`;qN*4!PN{M^I@n!RG3piq)QZ?tVJL(7>AXyp{gaDxD?V@Yr8r7"
            b"r!(yWy!%X2*RCI%Q8cxlPQ^Z%{i4a)0D-bLWuvFPl!IK~Z1Ej6t-{av(GouqFdL2ZXXGt=*VMD$a1Nd_xnOH"
            b"Ipm6AJp7IgpMQ@Oa}&y~e@F3%e6oP3hT%AP-VVSor#)f?v7bh^*bBzsBK!PJGSnCeA@&Y2&wkI4vJLVKHXID"
            b"~DH9EMAwxV1IuAtzu#{8Y$-Ia8yo5mXc^t=uEofOw3w^$<fUlU<)3>4xveKc&^}8HR|zl1*&x4oyz`AHRI|R"
            b"72u!VV!tCi65N$(Za#cl<7_?ERvfQU__puVwx?0{29t~QVb^e<9lRZE&pgY#KGh~do-d=)x@BK3r-4D{1#uI"
            b"Py<=`%h>?2=g!Or6h-3$Ls7kGNgu7gRY_l~{9{}w7I+!Qd$P7cIv`R=R<uWq4}31xy4)SS3vj0r+6f|xfvi^"
            b"$sceqqIhSc}!<MWf^|6Ivsl$Vghq%hlL{X!;c~_DDH#R?W*qz>^h`t$u2}A)gjx6mt<x{z1S7zexmnlfNUG#"
            b"`WYFvxZXTUN-z{nExp4OuumL#ZNm9%LwyUF3I%xfSzMPpNzteqfwx3D7$6S=Q~Bg`CQqJbZuPm~7t?NE!LoM"
            b"h5H?fSx#xh94X1`{!@hxT8BCtE|jKB?=>PhAS%xVOB#?5t}9H$dZK>p<BYv^@5=Sdn}cMAlab@y<r4v~`riN"
            b"x&QkEQhBhVZ~Ml)`k)dePw10xE?+E9NqjwG|Ec)D|_iL8s`0kr8hh3gQ?Rz+L#uR+OM~*C?xZ~uormm-Aaqn"
            b"L!Z^qQj@Y3bXM!>_uh3>5Gz?4z6;6>0b8&U>4YT>f`$hxk>ip()JlwxDRaT;*y9{_(VJz{C0BTW(9FTG8}K<"
            b"V2H&QSfq<i@fylZur~^v7=dc;D>ha&kZO=2=B`D)bxEbg`>M;<O*KeFFLVg{@DME)9i>R@r;w!@d4Xke}2B-"
            b"2hAAhAkS~>B0ym-8~b9Hu&ED!y;$7!-GssRv#@}S!a>&a#N1Cy(Bnaq>bYLys=HTuJJ`fgz%Sl+|yP%C5%FU"
            b"N&K@1ad~#DJPG)s}jeOIG{U`k$)epu}YhoWBQ>x^90{L4k$KBONs#)9O5M@W^2O)HKU@&#PI6FUa}fJH`245"
            b"ZA<x5Gfw5f(libiVmK4cmilwgxR3Nq-7!DHl|C^*;`=rH}N!Ch-n+y{Z#=@(TEQeWG$wa`)X3TItmyl_>mEl"
            b"jahI9K7@twB1m%ma^T>mC9nRDm**703R_`Gvyn8kHVJBwN^$~w)@L&c)oSyfQv=;tC>F8(BnFQM>bnQ(Bx#V"
            b"wtiAG3j2N`K)uj8IuyEQBS-ryJ$82dQ*I$N%QS<&*LHn$18)s4HAgldpG&Kf)#SN&h*XF$OYjxKGzWthh#Y~"
            b"1v{Vi_&ooXCO4w%ZyL*?j5j>%Op#R|td<)VW6v8`iI?|K0-cxhzjpfB6i+awwALgxH}To$x}^75P*s)yc#`("
            b"9rP@&o<8x@RRg2;r>5OEI-OY`wk2lP9Ftjj>m}!MmfdiNGy8Q5_>&W=wjfCkv_PG!=qd%<+#D?F32B9#gJ5l"
            b"0XTWd~9%vbFXsBGE(UMVCU1-b;~Z~`o$rWIf{s%_{BU!&8~ES=kBwGMMlGt>Sv@Up4h`m<k&LUtP}lLli%4N"
            b"8*VDOR?UrGSL^nuv%%}O)5E!T2vd;Wft0R7GTZkjC7+jRXA4_e+LhFZmLcXE+4tgDkbtkV2G6_%qrF{Mir>e"
            b"1LGS~#5<M}C%YT79&MaeYnn#!@XHXuQk`AS!Hz$9>)!Ua@id9XjD5<=blOHTBhId`gqcz%r(s**^^9-a`;&V"
            b"x~O)mQHJmP`ADZ*0^xAhMg_7I-);9eo}qvAV~Ifb3%h>C37Krf2%f3k#15}ncs1oX+!KH+$dCc(_(T*RJIZY"
            b"G$iaR}Yt8!1BTEw=O?L+V!)Hh8Id*Ca~IWt7JmieO>6#at&VN3wOG=J3c+<Bh|Z2%kqo;IcUmIUAEUt`X3le"
            b"_IxEyi`A0G$-kK2o;)zAWEM&I&GDf9t76T!UUCxN7v@1QWRy)a-pGR{jTmd8+lWFTjgyy4)7*7LZ6{kVIS9B"
            b"Q}%&_chB=Se>~4etE8`zd~%sk(``eN>COvKk(f0(p#LaH=SIQwGNNK`&Q7^FyS!~GS|?{la<<SQ1_@P6wI&}"
            b"bMq3xZqh|4=x-m4W^SVcAkTK*Fx-B|h)%`y_+M1AsSsSm|99E!McPxE<v~fHWqV1Tw8f~@~sW@z^^A30s&~1"
            b"6gclH$vHOs7cxt;K`7u4Mio4``$%r(;Elxq>2jB-ohNc?C{!}4aXDQE6n@l+()9Zx3X6GeKDbeQtnv3e7M=*"
            b"3+Ids_0PwI0zI+1=f$8>r!&=!TrYX;CRse@xBU;x!q#)HHNHM0UVaACNv@BPtoL?hX&DFDF?IJgz!PhHg`(@"
            b"6p*YVYXqagrZ<NO9?ChTX9LCoUei3s$9PDk5A>WpEe2}sM4_(kgrvySv|C}jcUh&WYpN^ChZ-tLco<@i}62@"
            b"&JG4e=NOQrnj=86UR$KtaxQZiR-jnMLY+P2m8gV<8kB`Q{-JuvwEiX-SZ#jm7fN257OwiJvmfvw#CtE4&3VQ"
            b"10G=-S*DX#F((jm#s>@CiE<G;zJ{*xqnuOReLGn%P>KEfb=x<cUcX+Zwj{H~8ljB*n9r67-mL%+sSOG%axoD"
            b"Jxn^*zCevI;2*j*u=Qp?JdTgOVPZe4C~2^>GB)!_)_7}(S|H%!p6LGAgU>kF*4nhKs}L#=#Bl4@SDYcgcwVe"
            b"70b{~&xKjv7vcvA$UyXe(!d?SSm|czieAn(^`UmlIlsmPexbYJI^)Y1H#bpJfJWwNYznZt$G8#tRzb>uqk>X"
            b")@i%g!G78x=foqvDdM!jZ4vZ^Qm4{JA00sm!Xd@QG3x5!?cKwJz6Hc0t9>g%g`*@mQUuYanJQHljjP`DY9mh"
            b"NoAR4X&=9;mWF)>rlotg!HM?!c)mnm@iHgdI0x&U?-oqeB8jyN+6}L~E;Zg_ff`Re-)ZvRlDjJ1Kw-6$ILU@"
            b"N=il+PQ@r9Ivl0#dq!N~#hp5fkI+d}~g;;S)EmhW34{qAkeaGZYdQHH(D{48FTU#M=IM=ZJDhcE2^^T$GK5G"
            b"KqSxuSqs5Fr-RdBEYQ}>|LWiRI+K*D#_@tpsy)(nMpLWPyu*@w;4BvTQX$pPERtrr&f4x9%MyK!V(26b-V2@"
            b")YdomDRKW3Kit8y-H{zv0v`*kZVIi~b`)87sG5hL{WNX-CW6G*`=+n>wdR4z9ieEEET8)d-^D3pzMfTm@nNQ"
            b"UVy*Q5Yxcb+=KR(9|3`?t{l+nB`W@D{1D!<NWUiOIjvi8_}16CwTUq6cCpg{OjWAUH@XZd+^_9d%<wH3vU?h"
            b"KjRz5BY4B%?teE^pW#<D2T*KSGF@dN_fGBl9lUF%yWQh7rR=$^O!%2+)aBxKS%4=(*!p%7Gz=jJM9ED5`0ew"
            b"t9<E_9>P1$1%&Kjwa*!YcWZH?fI%>t+9nc`jO3VU$Xn?gp_@>b>Jea69PHnWea;%^l)u4(dZSXPODdHX0Ad3"
            b"-s9$~!;?wzi_7;clN;ds27r-mMAg$AJQ5Kt?L1lR)7owCuFW9o1>4EbDQ;G5d}YOQ5fo1Z*Y(*%bNPT>GyfF"
            b"nUwDy1%pDVNUusZz;rlLuIwAY!H-z^TiL5QCv|NbCt}Q?$ylvZqp@sLQt6)2-W^Jp<I5Mu@$VWp5zAX~ic(P"
            b"T(`sf~f#V%?wol3pKEgKjof~X-)=_J>AU?anc9`890%>fOD`jKzS5fJ2=vI0b&M}Si;{uj0Qm9fMn71uK$zv"
            b"v^!Uot$zJ{@$-@~f}YV#IruY;jGbe&dA5|TjIw&Oj*%&E*V=T7`X#jiFT?{J4g+3MnO!wr0j8@@*l7H&e-oD"
            b"#+G@G!8ZJkD4wna&!&_?nd|cc2mcN7HPe;esoqbtj%+v9z7$z1br0!_7iWy8{s4B4qmqX{Oo<j*ai{h8)f0z"
            b"Pl!BOKGB^Oh*f}2Ewn+$sZcaNgRI$4B_BKwFQHLMI_0Ztg&p;*Li8cxh>d6vr6&9~WYyICrShhfexqi<}dl#"
            b"f~emOg1UW9xl0o^wBX#Ig(n=%|K1P)f`<|Fj#Q)QLl&OUDLu>GNa8T*)RIJLDIfBSNfMz)Bi`iHrhsHsyJwO"
            b"kX9q?~J3AA9M%g$kDQ!Gn~b<{fB8hFrzmKu;~*2+I9$~347VY-r*GfE##;hJ&}O&(qPzNwK2hJ&!dvi2G%4W"
            b"50`F_2hUOoW6@=zBg&zRN3K<=mP9a?>tF%PLUfwl_*^UoN0eKW0GL6`S*!BM{)4^>)L;=cg3CfS&?@J3Fn_R"
            b"O4uUiDQK2GQ!<eE{1>Nuu4E!de1?!WnI&tVARr;ud+hy9@ow7nJF0M+j<oPEd)ZOm&n*FuLus;{q!K?ceJtt"
            b"<%on#rwR0iVcz?UHm0RlEsrh%?J@^W>*ko*WcW0Y=D^Avk=`Lha>GUkKEv?Hm9(=EPJI-Wvf_%19V>ADtr*f"
            b"ALb3<@cUla9T+CZo}Q!<x{cMBQZ7vtZYWL41Tw{cw4F(ua#45hKk^phwVCbTiVkz$#*>7C%{1Z?o27dp~`?k"
            b"~oB>`LQxk)(VY(LJOpKdC@<e9QWUiVY#tCj&A}ET01i=`Z^S80C1{<avht;cq4D$bmPOl-`ia06BVjgkriwG"
            b"^~`7G68VT#*ImaI=L7X&9!+8GTdn$WJpw9?*a~#7u;yjgl%uNuw>&<hAS3XZ3a1<)%WnJdKOmt%qZcQ?S<LU"
            b"$JTGmlQ36cN`U+}=ze-MlS7tZwF4EJ8G3z2|I>)6@Fs;Xibd0vmIN@__KidYl^^D}#M)N`|d+%`H(Y~q@jS-"
            b"t@Uy>~QCi6llKV$$26n`v=-U6H7$Gb;^;~VUMo|b>Y4|1fsp~}zezL_jgH`D)r;kN3VG%{U}-+PBA1<Ky(a~"
            b"eHcyN}!9*y2yZcxCOzDrwNKrpZc$Ju$%~s5R=JWTwlIp_kx0JO!q{lYwbVy6B>ki{XtgMAL+fSFr>Qlb2rg5"
            b"yqqIoK!9+cHPg)Y4uKb(~y<fV@ja=b^$d-M3itZb9kU{g;Uhhn8>?xF=C}1jpcK0QTC@+RW2Na?CXw8C&!V@"
            b"A_^TCGe+fp%u*c<!y~v#A=^$&`*#gK92qfxmgv`JGM*DqR1PFB6|5vMs|FZ~;&~aZS!^{!h+L$a?GyQiY2<z"
            b"RaBaw3RH{jMeefi*Wm;Ou^NyJ(`(R{zM_vS$6D`whxs~yeFICY5Y5TM^dKfl$@NIb`K%fanP5<*;YV7(Lq5Z"
            b"?)Yz>O!*nX#?*jALV9*<zpin5nP%XE6bqcI?0<Al60=yc#Y>&6O&q80<b$<OsWjR!e82o6H<jR=rJ`%}>qi+"
            b"eFA#94|<QGt%7=_E&%YstkraRC<o9K;YYWe~@)J2PkM&EOeZ+IkdX<XRwN=u}mQ3mFttCBSwyxw*ByB?Nl+)"
            b"Xv}sC{5FuiBIRJ`+r=8g=%~lm|Wu<L}}eReJ&TnJwdIjJP>@Gw*(`@gtk=SWrf-uAFiu*JMq0A9<}luXK4+d"
            b"-)x`h+97;}8pO}SnZ(*@#mcd*7^HhjZgu54DKv78q&~Z$DP0<<Mt-hu0oLd%fls7~9_Zzw@sT#Pu@zgu{45p"
            b"w7VwVg{m*XJK;55?ad$7GnOj|G?Z;ZTj$G(#X8IHH>^~Pi*UDM~xx&@jC=;Bu)U<8K+ffer9fi3A=5N<xhHZ"
            b"Uof`V6J`!t*+VG%tMD5(`?_v&VEj(ybxqS1DgS_7LyoQt|*(vXaT_Bp{r@~evcjUda|PVWxrFMBsRPG73eEZ"
            b"{5`N6@M*dm#H=nVaf(z$Y{rM-6&Ac>SJ=Tgn8dGo9+Tcd&_jYc96!PxPl?3#<Ad;QhYOFp{)1MRy+kys_8Rh"
            b"Qo_^9$VJMasf*wqPcBOFcxjibhVl<(PCDyMb%x|nUV9;lXiBhd*D#v%8?OCcE{mvmgvHQ2jiM&8h>?Lu?i*K"
            b"&46K)nLiAV!Rx>+SDGDTok!&Y+I<&1Z)eiSvf8Fqy@EaO%H0{ZwB+I_7<PN0+SR{LxBxRY`K^t)*grg6G2^k"
            b"_`s1=o+Eu9=@u<N6pM8JA(rE9KPyI)!Kgq~VIhgja(D5{nKbo!K!Tvu_{K8tjNepKXXb!1jF=<2mSue^~wd5"
            b"G(Na8y(Vy(*@yS8kL#DVNHHRpHO$N1y+b^mC0g<VVcbAOgmpKXJ68?`#VI#M#ZI)DHEY>NSs8l5*FREb#6W-"
            b"S)+?X4J0=s)cvBxdbSI2BE{c!ozoMo96b%OahcjdLUJqlY-d;%o`(fe6B)_}MC2g1c)ur$U4T%Mj5%MjvXak"
            b"Q>u7Z+XAc8wMx*;h7zB7#%hwJaj#w-eqgLCV35(&t7TBBkktysqO<a@KY_x&(c)Lz@OElB~#%|&1tLK7Gxg^"
            b"Va;m)6oU>NZmBk@IU^&jezsMxBja_A^tE}n2ZMKNue{HSGDRwVpn*<{r6!F-XB#nOIH@<(tlmY9pyNXE2TAq"
            b"2UoEk>w!WDSyoY!3TF`9GI`ZvtewU@A7(JCdMnB8Cn2O~TYfx{ONd;NB74@d%Q`LEz>OhYb5w5ShjPIy)LWV"
            b"A`e);Y6{ix4nsrK}X7L+#^G99d)Xz9qTThr=m0cOvG_RM5dB8#u&$+X;P2zo29Yh%8sIv$LwrPF1e%K_imJN"
            b"G(PWHf51U#^ws*GnkLM84Hn;Fevnj^KiwmJN<|8LBS1u3z)J<JBdTrb|HXs#_##Dp%z7i4FPi7)1v<%$D9=U"
            b"(a-5I9PsXtm6teu5|U~8k}BbSJrrGIgnBnXvb|6ev;-B`j1-<w|fx2%Vsl5^1?<e(FqYCrDY#0jAi31HB8Yi"
            b">53wSltjPat^4?8LKSl=cmv<kUA`uiXugchYES6f<UD($ERK$v`if|>;Pqt4VKb~OQ-%A5BHsg8Y;|o&p;1P"
            b"Q1pMp5iOR0l``}tty4USScwK`1BGHo#aA1d`Eg*-<C74xskrxOA*ftm@@Ev;U1^zI>`#rBqe8rydPG_isa2b"
            b"_drEaHgOLT>98I9M@(X{6}Y)M>ZGD*PIuaxdg;V{vG;IcpTSK@S5g^mXGznpR(Z-ExGNblOlXTQR`2VWm`4Y"
            b"zmr`|jRBLwhTuQ@X{9y3xS(&MRfznngLfM}wd=@6+DecV{bZn>rGzHalO6*gxWh_O3f$%8Rb`@$VgMR-)8yB"
            b"ZJrKH5X({J#3|-%v2?J#IZer(VSALxBa8gUW&)P7N&#lr;MDY7*DXNrdDPk?l}EIf6m~@{3wo(!kvh>x&X++"
            b"1mLzyhBD+0M(q!G%Tql>Qmyo^w_?5+qr>sA*_jTGC&E%5)78z^h^e^4*@+lCY)2|SsdHJXC1iG8L{|Sxt=Vo"
            b"rB$OvyzY_BV$66PV+wy{|ZN*2N5?4EP`rFwhR>#n7F6{2$RShS5>uT2Z7A0IGc7nC6cIKXx3z(D99nLuAQ#_"
            b"55#BK+}`NX^=GMK4W4h<TtPO*Mw6IJ)O?SObk4~+K64&2Pj=vzHi><p=yKGrPNHyf<egotTas=ZOIS@VqtA="
            b")SU?ux)|blca%z*8mq($jV3W2+8McnW=rCE_1e!2l}<$y%{>*5h2d+a1nQB?PPwlTL$Zk5&(<Rx{CbpCdA1D"
            b"5trl7`^UJze{(EhB8C1b>uf7dEIuh?QnSzu5mUEEjR>jP9wGd7OM9-(K=28@L}(1SCw4yFmKVWxzr|VMzMal"
            b")D?AM!pIsY%9<DZ-N9yy?P2C9TxMMz8B~viP#{M+p<Vkz*CshA`F?^c7oSZtJKE^+sAaV=d3^-}&&bt5%b32"
            b"g5%tNfctJoaH?8SvpZ27gw%hJ5j4c|PHfNN4#m6LHEnhMsvNa=&V`|}e+SWFrf!m;zF|QS=a^W{L^EXeSIOs"
            b"ZU<Qube5KcJoWv`%A!unI$Hf|IY?RRZNav?QpJF;@PSJ{k*Z_SCeWR6AAbalIOSxtV26Jo9r!zzK|jFvSsTN"
            b"0|q*~#e#`%-jl8k5ysZN)5GM}OQUIGfJy{TF1=Zh0Rkm|Xez<*e$2`rK{X1CWIQUDCLX)YkHsLErKi;jb*G&"
            b"{f|we7?}#+m5HAdWi2L<*Qg8j`CGj1?7)6x?bC|-{hifO<bi3{sZMTWYO()vFMa#<d}A@j%6{ap`vu77kjRo"
            b"wyeQS!i1R{B#_yLzl9snx+iECbA3y1(UMatfo(PckG3SED;W0phK`4Uscs`k=Az*Ke+%&1Lb{h_CeB24k9Dv"
            b"PH<!uj3imD;<hjVAnL8X&nITn6x3CgUvelmLlx3$a_z1sNqf@$hcDkWgBC#ow^=g}GG8nZmNYr+Gqc+QOQ`n"
            b"F#F&zpb)Bc!E@mTX_yarb>M@o6|*sa1TI#(*Bg}3$WEUz@j0w7BX<zl2bnh6pdZYee=afOBDMjI%mW@;L+Qc"
            b"RVTd-~3ujE0j)eimc6C4=E^@~TT|>jY+6ilChC7Hb8O<yt>*St*&tKa|aunnh~}$)Figg-rTpy)y{U59V#$y"
            b"oGis+p9z>T}RpqCe>4Li_wqeut8sNqD}9OK97`>ntD{_-IDPNd0n(?O4&vGdf}5AW90$52#F}W=s+|-MLzft"
            b"<umMwnOzY%z~lw}p$+(oOt8_*spQSkg{%azWJ;bv?ULGoc0CBSn-{8~ov=eU%FB!FE>2If>{~2a>BcWe7Eq2"
            b"KC_L4C6~Iyph@)<ZdoyGk%U>%F$6@#(C3rm6QC4>6PZcB2wt{Q9U{!poreo@)u==tcGiOp-mwG$x>6Pl$c9)"
            b"<*Xt|ysSQdSd;}IJAtEGFRS87JA%0ZS`N%P0(O8%`);gyDat2o`7ewr0!0afUuY3V2Zu(gieOXsRAp@|4i6@"
            b"xM$X_!7`K2P{3#3LzADOK$_3wy)h8K{*5Ix`?;DVCi=#fR;{ljM{Pi>my?i?<~In=V0vTgzI&RBiS3{i-m-r"
            b"AcbxhuS^=2+dhIox!Nx3(mD6N*+!P#0d|2>}n^@84Q&Br%&koD{-!uosU{%$`$C2;lOV4*5EqT?qBJH{DD&Z"
            b")I0n0bAPm3iK?ne7O>-=`@_TD|6&?zu-`|Fuj1{rc=#9o`oHV(kI8(TRV)|coM1ZY-FxB4m01DV(P4ZR1nT?"
            b"s<Wjc^hmeOPHV9tUW@)Nx;$2Nud(mZ?o+}o%=E{zP6B``k)R;KDSdKcOHWe8li)4i>m#}S-^e-YweoM2*)Kh"
            b"O81f_DzZ9RjHD>iApW@uHR;qJk+Zdeo7!Ac>Fj9Dl<6mztEJ~Qx4C#4AmLD{G`Pvk*KBUQ%FEN4n1e!kkJ8I"
            b"FRc(|aE9Yh*#*25ugY76&dTTT&QqqM@vUObhe;O*VV#YUNb<HD7nbZ7hRJpvv?J{DSW=ARFOgiYU*Ys_`p}R"
            b"%N}(#V`U=Sp(#$hqpB*o(Qxpd6Ly9k*sx1;+q_sQ8&64+b=+M0!?@gbikO8hCM%W78gKAf#$Eh0%#rBy)#w("
            b"!5aL^RLepgKOAIb*|u=M!*Wb!A0Nx`dNddh(!=960~baWtK`i+s*OQxkBlv6HcoF5kO3>OBp`@}rKmW-8?p^"
            b"g$UamXTU2B7xpND4SNFC_$Rj27)rwdu%`-wzO%CR@&(>nH9rlN#FwQaJ-y_K0RMaqND|>FSugI`nMpHs(QV!"
            b"c=5+(X~r1Aq5J?3qgyJinw=SDnY&C_l(6_o;!2Fo8o*<F8tK3S*{PwYZRl|(HS(Z%Ja8!I<q@Gzat2WPX<cs"
            b"x8B?G6to^xa0MjT@6f*wSoY)f$l7-D90Q;Z|qWbFW%>jK}Lrzan-$RtaHwP|;5n2o+~ny<Th^jZI~AK38t#s"
            b"L#>14s0uC_rkV`Zt~HC=WCNJqG_JN4(7tas-v1hS@kLJU5zm6RvYNcU)qP#0erI+ercS=wL@ClxfbYBGf91^"
            b"W^99#&~Q2Qq%3-FnNvM#QqXG!?-s*o-JhT0AE$zVRXLq4q3>1kW?5`!>nBW+Zt}WTCUXl_cEt@1z6g`ulXmk"
            b"|on>w*Xmw|I=Z4{en*5H?{i^70Y;82vjKUg2Q@qHfx|+4Um5!v=Kn(>xwFpCfe&Z|Q_h==*ZgXxWbRJ|_E{+"
            b"pVc?AqRF?EMw8vkUq-CA>m@v6ZF@u$itVW%$lb?oOs1GE8lwJT%Sw7VGq87iF7J)`oT;fQb|A=Kz7%YV{na1"
            b"aa{?7<mWoHShl?_PsNAwyKffcl0!vA}Wg0#&6<C+EK$dth^{att-_(E`OW%4o;&@#M{5At5>ymuuXe(*ZByU"
            b">e^<a%ck6I1t~(bO|>7U;_Wm#R)uc>@2CofvnyyXYzAxQhU-5(2HbWl+uBfb=qdErmVivHe#2Wp%-GkUR^L="
            b"b;Ht4r7dAkiIH?;t@49H75lB3)1)=vfg>Nk{5IhR_qIce6y0vkJc4{+n$3>MmiNo~%>oF;IOhBYabZ)1hlxG"
            b"Z&sKxeh0)!E!xb_bS$B^fvun9Dls9L~mz+L{n5E;IcKU`8wzyD<BUM_OJ90*_U}uDBbt;N!9xrHY9sdg?0xW"
            b"*KJwpSmt4LR>InGSL@U%}@;Ys58ma2@YtkiPkigh@_bv+g8ZCDX;k-2kAoDv8}AZ4*LZOu%$;B97DmNS$$kb"
            b"!Cz$IT<jZCM?U!@~v_h7;eI@jO$o{ig1t%<L=18V$WJ`36hY10WHe-s%uvo!sgGT~sW&@F4NlQ(K>b&!#!!T"
            b"pGcHM=Lltsv1%G#5yBr1+>-0ue1bqRl0MfIx++Q$4FFd)PVv2t&EUeg@;p}vTLO#HoLGi6SZ=SRlPcuh=VCh"
            b"v}{g21ConJN>u|!Z_>z?&wpEmxpX$mhe1%ep{f{`xJ^>;nS+GRyHkksBRLFf4NoV2VCr*iXmv}K@w|+M)dbF"
            b"!r}PeQf|-H~W-md_l(IunmS&>yg7HV`HfUSKb}%-jyN<QEw=y?xoiBT~l<ny_SC;Cp+>q3Y9Tz+znoi$+8H^"
            b"r~*U4ZUTq<w8@l~)td)pVMig6x1EcLlx#B}ALScY8n%ybHvya1<7r-wBkyCW2PbX+8i)M^{tARC!nF@Y8Ixu"
            b"B3t$aP7d@TXebNfeBC+wf_kgdS;%zmYKK8Wh`O!}^c@%W1hP$2BeC)QK*VXzC<~4CSQD5Lb)!oGCD8qez|3C"
            b"^+iUojz$r-PItDVj-sZgav6Whi0IF7i*S;>Sz4XgZI%QCM<?16f_D#2N;ZLyc%euWf73FOx)sGZJum{ZrWS5"
            b"Ig+Zp9@Yup3D=^;=9Nbgebc8=-)l7K1u^dm1-WbX<OZZMp;-*P)e%iKQM=q_tm0N!+&_HR8XG|es<PaFFgfY"
            b"V5HHF!b{nQut}S`0!-&7bW80;$b(00?aQ*+ox4JeW^zdENT+|9aeyx<fw&%4p;JONFD=R_K%uV98Qs}J;1QU"
            b"nV<r}hu+b-{Nbd?hcs|LUbUhxIE?GU21^>Upl*M+Qt<6BTueMBO+o#E~3Y%jO(vz$;$u`;V$TpmM+H+E>Zfn"
            b"Bxp%DkfMoI$Uwh*O5;EroJhtbFUsvfp9jW#l(bV{XKlVNW`Z1vIe066emzS?FAagrBb^E9@|jL=n{|!RUidW"
            b"sCY5Hrw-JfF5&<<uboyS&39H+H|MbaeXK2Z{=7`m_a4}IbG4k_tei|iO@2~f6@95VmNIQZ1)`gd5pijmd|v^"
            b"{5yuSlj+yk7g=>j^-P9mOQCMc_1-4+4t}5a)$)3@MnkT0)BlOPyE@laYa6tYQ9==n7pi^OkoPbIr<x{U2C(G"
            b"lN<P`s3`28Ra`9CbtGRX1%Yswr*=^U`2eXI+EY5H$UHA6(Rsmz#uwo9DdaW+h6nXgZZsBE{wY;rhrdGO98zf"
            b"|!`Q;QL4vnoIBgE}F9wQm9(BC9^uxV6K&b6Vx|9bxWpZ#0zl&HetfF1cW!T!K!9x??fK%RrNz2e-I;rcAEj&"
            b"42;FaP~6PQSyFe1Do0GM!>gX}_T9K>miHK;YB^k|048JOV8TeJY%FIQDH5cxJlK;5~fpXZ>S$OazrFMzC$wX"
            b"KoD-(r^I?17RnG0+7br?APhcr2`w_>uH>+R!`%zS#xNB{Exq%p7$<JkFPXpyy`&18m8ht`X;n#Odzn-&qNy-"
            b"r;8;#PAIYxF(Z|I_R_yHLuESiKbc%ih@KA9gZ!O#Mlh|&KAl>)PYpX7{i8FfW}9kVBjJv^3Me9po&`x!Zw-l"
            b"T6jW`b8*mG14|xH>40GEcjC|%ayC>Hdz3TY-3jP7lQDYrZ8_6IW96AMBxP%7YT*<kFb=)!79Ng7U6HHb6{`+"
            b"${D?Gu&bn>STun1o%Gzk(%sltf>iaR8Ynb!A$7UqLU7Pd?sh6~^I0k9-VHq?pl7@KD~ql4=tw{9b;Bov~t87"
            b"n5D={@1F;WUY9vZRGqef$&_CxhHZr|4aaL_{=MTY`k~Lb1?--Zl8?*iX!r9&iy-&N{*Baq+$EQJnmN>I^jgb"
            b"jv%BK1C|DP{<^I;IEo-n*yLD_F!G=<pb(n{21*Q>m(;xvy-cHZhto&BeCp=qeV3>KeQ_k?fvCd{B^h{u4Rm)"
            b"CvI<r^n~RICB>KVOZZBc`8JdTRU}dCdb7I@R6`IBnDTe-8MFKH?DKK|{P*|9YyrmKD#qWMZj`t9ZEw}Irw{N"
            b"$g?Z2Hs{rQ&*`RS3V?>FW>y{9bT<Y|~$3A|Voar1+Y(b#^Tpxkp`Yy2Bb25uGnB!*afWvU!o``Rk`VAib9X~"
            b"X{y)o{keyavf+y&9*fg2W`Mrx`@aF}^#=I8}F`2B~Z$IE6=yr~}jCIjuQ3NB<vhh#>=tf*-%!_i@%em6WC(b"
            b"K9`(?TzijUsHXJ1Gzl2o30hUy^1<)9GM1=-@a>;6R93vAwlopV}0A`3^(aP1VBS;2(0x2_$w&9ouMAICq;06"
            b"!RINC6FGCX9jOoiexd>oE+r9#n^QfYNNy)8QELO{fekewa%bgTB;u0h!v_nt;1+F$5;#p*075T@n#ciitKJB"
            b"wruOn`*!$j0GLg%)}WrSVooGVmGRkJygrUH*>;R}NlmpMHkZF?<V^9<moe@>lcU<8!L}^2bVUm_u~FQ|WJ=h"
            b"<c#R;S(vWrBt?)ph^<!ddaksZ3(^jKe7EEBANLG;Iv>lwz70s&vcH)7q7Y7b&DiAD)hgJ8mZxwkdZU<B)M_Z"
            b"mZhC(WjO04loar@c)HW*MCkK5GBN@nV{vKHdA^z8~@i~^n7uh!un%_^nbfs$e)MqLi8owVce>MB|TVERxydG"
            b"bb}h;BA>2CY9iScI~M!0IFgCnOh}Z6XoGDKxl%&hRJM@Pv?kc^fv*zL(0=<1|(wzpch?A<C+p(hvYJ@^jVaR"
            b"z+Tvcd9MHg<2g#_Su;C;<j-b;y66u%#<~W`J#O4QyJ44fz4@v>P#als`);00JUvN8RQ#s`Y>SLw<4$1WI_{D"
            b"MU*RurxmK}z<cGO#pG99^p^ovW(*R<0ki(}wHQ2#8w>=c>Z$}aMt99{cjx5O?+sF6Y9{;9V+1mAlV^_wI!q}"
            b"p2if*y4p<B11e4X3t9k(O89e?gr;4dT>|19Vmew%+{{Ys=;!g"
        ),
    ),
    "data/5-sizing.csv": (
        ("component",),
        "bd0180cdfb3c0bb99014c37d95975bf1ab9ff8eb8a61fb5bc0ec55b1010cfbc0",
        (
            b"c-oDS&rZWI494$$iadZ1r0bxF(=>5FY~s&}TV)a#S+q%IrwDj@+`)k%O+xa)Ut)hh>kE0Da-vjVk{ml!rJ_L"
            b"Zg(Tt7g*+!~CzQgZfPGJ)Q0#ghOe%j;7Y18`NP#1#m+y`0VMckK)rkon3EB&2q4u!*jk!93sU8W3(cNtJPD$"
            b"Q47|NeD4XhgQO$$%|bGau`)<P+e!xUW@W>exq&SIxx;hbQ74z-<j<XBz*I697&43`gw5hr_7Xln55rFN%6sy"
            b"1=tbRcfR;md7v(!2y_G!K`5Xt(pT`A{KscM}PgEZ~>H73_}&zW}r^n~M"
        ),
    ),
}


def csv_rows(data, required):
    reader = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    try:
        header = next(reader, [])
        missing = set(required) - set(header)
        if missing:
            raise ValueError(f"line 1: missing CSV columns: {', '.join(sorted(missing))}")
        if len(header) != len(set(header)) or "" in header:
            raise ValueError("line 1: duplicate or empty CSV column name")
        for values in reader:
            if not values:
                continue
            if len(values) != len(header):
                raise ValueError(f"line {reader.line_num}: expected {len(header)} fields, got {len(values)}")
            yield reader.line_num, dict(zip(header, values, strict=True))
    except csv.Error as exc:
        raise ValueError(f"line {reader.line_num}: malformed CSV: {exc}") from exc


def format_key(key):
    if isinstance(key, tuple):
        item = repr(key[1]) if key[1] else "(no work item)"
        return f"{key[0]!r} / {item}"
    return repr(key)


def add_record(records, key, value, line):
    identity = key[0] if isinstance(key, tuple) else key
    if not identity:
        raise ValueError(f"line {line}: empty record key")
    if key in records:
        raise ValueError(f"line {line}: duplicate record key {format_key(key)}")
    records[key] = value


def key_differences(expected, actual):
    errors = []
    for label, keys in (("missing", expected - actual), ("unexpected", actual - expected)):
        if keys:
            first = "; ".join(format_key(key) for key in sorted(keys)[:3])
            errors.append(f"{len(keys)} {label}: {first}")
    return errors


def check_assets(data):
    expected = {
        f"CB-{owner}-{number:04d}": ASSET_CLASSES[code]
        for owner, start, codes in FROZEN_ASSETS
        for number, code in enumerate(codes, start)
        if code != "."
    }
    actual = {}
    for line, row in csv_rows(data, ("row_type", "asset_id", "class")):
        if row["row_type"] == "coverage":
            continue
        if row["row_type"] != "asset":
            raise ValueError(f"line {line}: unknown row_type {row['row_type']!r} for {row['asset_id']!r}")
        add_record(actual, row["asset_id"], row["class"], line)
    errors = [f"frozen asset IDs: {item}" for item in key_differences(expected.keys(), actual.keys())]
    changed = sorted(key for key in expected.keys() & actual.keys() if expected[key] != actual[key])
    if changed:
        first = "; ".join(f"{key}: {expected[key]} -> {actual[key]!r}" for key in changed[:3])
        errors.append(f"{len(changed)} frozen asset classes changed: {first}")
    return errors


def check_backlog(data):
    actual = {}
    for line, row in csv_rows(data, ("row_type", "id")):
        if row["row_type"] not in FROZEN_BACKLOG:
            raise ValueError(f"line {line}: unknown row_type {row['row_type']!r} for {row['id']!r}")
        add_record(actual, row["id"], row["row_type"], line)
    return [
        f"frozen {kind} IDs: {item}"
        for kind, (prefix, width, last, gaps) in FROZEN_BACKLOG.items()
        for item in key_differences(
            {f"{prefix}-{number:0{width}d}" for number in range(1, last + 1) if number not in gaps},
            {key for key, row_type in actual.items() if row_type == kind},
        )
    ]


def check_requirements(data):
    actual = {}
    for line, row in csv_rows(data, ("requirement_id",)):
        add_record(actual, row["requirement_id"], None, line)
    return [f"frozen requirement IDs: {item}" for item in key_differences(FROZEN_REQUIREMENTS, actual.keys())]


def keyed_rows(data, columns):
    records = {}
    for line, row in csv_rows(data, columns):
        key = tuple(row[column] for column in columns)
        add_record(records, key if len(key) > 1 else key[0], row, line)
    return records


def check_exact(data, columns, digest, encoded):
    if sha256(data).hexdigest() == digest:
        return []
    reference = zlib.decompress(base64.b85decode(encoded))
    expected = keyed_rows(reference, columns)
    actual = keyed_rows(data, columns)
    errors = key_differences(expected.keys(), actual.keys())
    changed = sorted(key for key in expected.keys() & actual.keys() if expected[key] != actual[key])
    if changed:
        first = "; ".join(format_key(key) for key in changed[:3])
        errors.append(f"{len(changed)} changed: {first}")
    if not errors:
        for line, (before, after) in enumerate(
            zip_longest(reference.splitlines(keepends=True), data.splitlines(keepends=True)), 1,
        ):
            if before != after:
                errors.append(f"first byte difference on line {line}; keyed CSV records match")
                break
        else:
            errors.append("the frozen digest disagrees with the embedded reference")
    return [f"frozen bytes differ from the pre-estimate package: {item}" for item in errors]


def frozen_errors(root, present):
    semantic = {
        "data/2-cbom.csv": check_assets,
        "data/5-backlog.csv": check_backlog,
        "data/4-traceability.csv": check_requirements,
    }
    errors = []
    for path in sorted((semantic.keys() | FROZEN_EXACT.keys()) & present):
        try:
            data = (root / path).read_bytes()
            failures = semantic[path](data) if path in semantic else check_exact(data, *FROZEN_EXACT[path])
            errors.extend(f"{path}: {failure}" for failure in failures)
        except OSError as exc:
            errors.append(f"{path}: cannot read protected CSV: {exc.strerror}")
        except UnicodeDecodeError as exc:
            errors.append(f"{path}: invalid UTF-8 in protected CSV at byte {exc.start + 1}")
        except ValueError as exc:
            errors.append(f"{path}: invalid protected CSV: {exc}")
    return errors


def git_bytes(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True, timeout=30).stdout


def git(cwd, *args):
    return git_bytes(cwd, *args).decode("utf-8", errors="surrogateescape").rstrip("\n")


def is_text(data):
    # Use Git's EOL content heuristic, independent of attributes and diff drivers.
    data = data.replace(b"\r\n", b"\n").removesuffix(b"\x1a")
    if b"\0" in data or b"\r" in data:
        return False
    text_bytes = b"\b\t\n\f\x1b" + bytes(range(32, 127)) + bytes(range(128, 256))
    nonprintable = len(data.translate(None, text_bytes))
    printable = len(data) - data.count(b"\n") - nonprintable
    return nonprintable <= printable // 128


def text_hunks(repository, path, *options):
    diff = ("--no-literal-pathspecs", "diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color")
    # A literal pathspec can also select descendants when a file becomes a directory.
    comparison = (*options, BASE, "--", f":(literal){path}", f":(exclude,literal){path}/")
    raw = git(repository, *diff, "--raw", "-z", "--no-abbrev", *comparison)
    if not raw:
        return []
    old_mode, new_mode, old_blob, new_blob, _status = raw[1:].split("\0", 1)[0].split()
    sides = [(mode, blob) for mode, blob in ((old_mode, old_blob), (new_mode, new_blob)) if mode != "000000"]
    if any(not mode.startswith("100") for mode, _ in sides):
        return []
    for _, blob in sides:
        # A present side with an all-zero object ID comes from the working tree.
        data = git_bytes(repository, "cat-file", "blob", blob) if blob.strip("0") else (repository / path).read_bytes()
        if not is_text(data):
            return []

    patch = git(repository, *diff, "--text", "--unified=0", "--inter-hunk-context=0", *comparison)
    return [line.partition(" @@")[0] + " @@" for line in patch.split("\n") if line.startswith("@@ ")]


def run(root: Path) -> list[str]:
    root = root.resolve()
    errors = []
    present = set()
    for file in root.rglob("*"):
        relative = file.relative_to(root).as_posix()
        if file.is_symlink():
            errors.append(f"{relative}: symlinks are not blueprint package files")
        elif file.is_file():
            present.add(relative)
        elif not file.is_dir():
            errors.append(f"{relative}: not a regular blueprint package file")
    for path in sorted(MANIFEST - present):
        errors.append(f"{path}: required blueprint file is missing")
    for path in sorted(present - MANIFEST):
        if not path.startswith("tools/"):
            errors.append(f"{path}: unexpected blueprint file")
    errors.extend(frozen_errors(root, present))

    try:
        repository = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
        diff = ("diff", "--no-renames", "--name-only", "-z")
        worktree = set(git(repository, *diff, BASE, "--").split("\0"))
        index = set(git(repository, *diff, "--cached", BASE, "--").split("\0"))
        untracked = set(git(repository, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    except (OSError, subprocess.SubprocessError):
        errors.append(
            f"docs/blueprint: cannot compare the checkout to pinned commit {BASE}; full Git history is required"
        )
        return errors
    for path in sorted((worktree | index | untracked) - {""}):
        if path.startswith(("docs/blueprint/", "blitzy/documentation/")):
            continue
        details = []
        for label, paths, options in (("working tree", worktree, ()), ("index", index, ("--cached",))):
            if path not in paths:
                continue
            try:
                hunks = text_hunks(repository, path, *options)
            except (OSError, subprocess.SubprocessError):
                details.append(f"{label}: cannot read diff hunks")
            else:
                if hunks:
                    details.append(f"{label}: {', '.join(hunks)}")
        where = f" ({'; '.join(details)})" if details else ""
        errors.append(f"{path}: differs from the pinned commit outside the authorized write set{where}")
    return errors
