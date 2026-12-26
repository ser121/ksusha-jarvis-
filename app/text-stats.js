/* Explicit local text statistics. No API, persistence or agent execution. */
(function(root){"use strict";
const MAX_CODEPOINTS=8192,MAX_UTF8_BYTES=32768,UNICODE_VERSION="15.0.0";
// Base36 inclusive ranges of Unicode 15.0 categories L/N and M, generated
// from Python 3.12 unicodedata; fixed across browser Unicode versions.
const ranges=s=>s.split(",").map(pair=>pair.split("-").map(n=>parseInt(n,36)));
const WORD=ranges("1c-1l,1t-2i,2p-3e,4q-4q,4y-4z,51-51,55-56,58-5a,5c-5y,60-6u,6w-jl,jq-k1,kg-kk,ks-ks,ku-ku,og-ok,om-on,oq-ot,ov-ov,p2-p2,p4-p6,p8-p8,pa-pt,pv-s5,s7-w1,wa-10v,10x-11y,121-121,128-13c,15c-162,167-16a,17k-18q,19c-19l,19q-19r,19t-1cj,1cl-1cl,1d1-1d2,1da-1do,1dr-1dr,1e8-1e8,1ea-1f3,1fx-1id,1ip-1ip,1j4-1ka,1kk-1kl,1kq-1kq,1kw-1lh,1lm-1lm,1lw-1lw,1m0-1m0,1mo-1nc,1nk-1nu,1o0-1on,1op-1ou,1pc-1qh,1s4-1tl,1tp-1tp,1u8-1u8,1ug-1up,1uu-1v3,1v5-1vk,1vp-1vw,1vz-1w0,1w3-1wo,1wq-1ww,1wy-1wy,1x2-1x5,1x9-1x9,1xq-1xq,1y4-1y5,1y7-1y9,1ye-1yp,1ys-1yx,1z0-1z0,1z9-1ze,1zj-1zk,1zn-208,20a-20g,20i-20j,20l-20m,20o-20p,21l-21o,21q-21q,21y-227,22a-22c,22t-231,233-235,237-23s,23u-240,242-243,245-249,24d-24d,24w-24w,25c-25d,25i-25r,261-261,26d-26k,26n-26o,26r-27c,27e-27k,27m-27n,27p-27t,27x-27x,28s-28t,28v-28x,292-29b,29d-29j,29v-29v,29x-2a2,2a6-2a8,2aa-2ad,2ah-2ai,2ak-2ak,2am-2an,2ar-2as,2aw-2ay,2b2-2bd,2c0-2c0,2cm-2cy,2dh-2do,2dq-2ds,2du-2eg,2ei-2ex,2f1-2f1,2fs-2fu,2fx-2fx,2g0-2g1,2g6-2gf,2go-2gu,2gw-2gw,2h1-2h8,2ha-2hc,2he-2i0,2i2-2ib,2id-2ih,2il-2il,2jh-2ji,2jk-2jl,2jq-2jz,2k1-2k2,2kk-2ks,2ku-2kw,2ky-2m2,2m5-2m5,2mm-2mm,2ms-2mu,2mw-2n5,2na-2ns,2nu-2nz,2o5-2om,2oq-2pd,2pf-2pn,2pp-2pp,2ps-2py,2qu-2r3,2rl-2sw,2sy-2sz,2tc-2ti,2ts-2u1,2v5-2v6,2v8-2v8,2va-2ve,2vg-2w3,2w5-2w5,2w7-2wg,2wi-2wj,2wt-2wt,2ww-2x0,2x2-2x2,2xc-2xl,2xo-2xr,2yo-2yo,2zk-303,30g-30n,30p-31o,32g-32k,35s-36y,37j-37t,380-385,38a-38d,38h-38h,38l-38m,38u-38w,391-39d,39q-39q,39s-3a1,3a8-3b9,3bb-3bb,3bh-3bh,3bk-3cq,3cs-3m0,3m2-3m5,3m8-3me,3mg-3mg,3mi-3ml,3mo-3ns,3nu-3nx,3o0-3ow,3oy-3p1,3p4-3pa,3pc-3pc,3pe-3ph,3pk-3py,3q0-3rk,3rm-3rp,3rs-3tm,3u1-3uk,3uo-3v3,3vk-3xx,3y0-3y5,3y9-4fg,4fj-4fz,4g1-4gq,4gw-4iy,4j2-4jc,4jk-4k1,4kf-4kx,4lc-4lt,4m8-4mk,4mm-4mo,4n4-4oj,4pj-4pj,4po-4po,4ps-4q1,4q8-4qh,4r4-4rd,4rk-4u0,4u8-4uc,4uf-4vc,4ve-4ve,4vk-4xh,4xs-4ym,4zq-50t,50w-510,51c-52j,52o-53d,53k-53u,54w-55i,55s-578,58g-58p,58w-595,59j-59j,5c5-5df,5dx-5e4,5e8-5eh,5fn-5gg,5gu-5id,5j4-5k3,5kw-5l5,5l9-5ml,5mo-5mw,5n4-5oa,5od-5of,5pl-5po,5pq-5pv,5px-5py,5q2-5q2,5q8-5vj,5xc-651,654-659,65c-66d,66g-66l,66o-66v,66x-66x,66z-66z,671-671,673-67x,680-69g,69i-69o,69q-69q,69u-69w,69y-6a4,6a8-6ab,6ae-6aj,6ao-6b0,6b6-6b8,6ba-6bg,6eo-6ep,6es-6ex,6f3-6fd,6fk-6fw,6iq-6iq,6iv-6iv,6iy-6j7,6j9-6j9,6jd-6jh,6jo-6jo,6jq-6jq,6js-6js,6ju-6jx,6jz-6k9,6kc-6kf,6kl-6kp,6ku-6ku,6kw-6mh,76o-78b,7ai-7b3,7sm-7tf,8ow-8v8,8vf-8vi,8vm-8vn,8vx-8vx,8w0-8x1,8x3-8x3,8x9-8x9,8xc-8yv,8z3-8z3,8zk-906,90g-90m,90o-90u,90w-912,914-91a,91c-91i,91k-91q,91s-91y,920-926,94f-94f,9hh-9hj,9i9-9ih,9ip-9it,9iw-9j0,9j5-9li,9lp-9lr,9lt-9oa,9oc-9of,9ol-9pr,9pt-9se,9si-9sl,9sw-9tr,9v4-9vj,9wg-9wp,9xk-9xr,9xt-9y7,9z4-9zd,a0h-a0v,a9s-fcv,feo-wi4,wk0-wl9,wlc-wss,wsw-wtn,wu8-wvi,wvz-wwt,www-wz3,x07-x0f,x0i-x3c,x3f-x56,x5c-x5d,x5f-x5f,x5h-x5l,x6a-x6p,x6r-x6t,x6v-x6y,x70-x7m,x80-x85,x8g-x9v,xaa-xbn,xcg-xcp,xde-xdj,xdn-xdn,xdp-xdq,xds-xet,xf4-xfq,xgg-xh8,xhg-xiq,xjj-xjt,xk0-xk4,xk6-xku,xkw-xm0,xmo-xmq,xms-xmz,xn4-xnd,xnk-xo6,xoa-xoa,xoe-xpr,xpt-xpt,xpx-xpy,xq1-xq5,xq8-xq8,xqa-xqa,xqz-xr1,xr4-xre,xrm-xro,xs1-xs6,xs9-xse,xsh-xsm,xsw-xt2,xt4-xta,xtc-xui,xuk-xux,xv4-xya,xyo-xyx,xz4-16lf,16ls-16me,16mj-16nv,1d6o-1dgt,1dgw-1djt,1dkw-1dl2,1dlf-1dlj,1dlp-1dlp,1dlr-1dm0,1dm2-1dme,1dmg-1dmk,1dmm-1dmm,1dmo-1dmp,1dmr-1dms,1dmu-1dpt,1dqr-1e0t,1e1c-1e33,1e36-1e4n,1e5s-1e63,1e9c-1e9g,1e9i-1ed8,1eds-1ee1,1ee9-1eey,1ef5-1efu,1eg6-1eim,1eiq-1eiv,1eiy-1ej3,1ej6-1ejb,1eje-1ejg,1ekg-1ekr,1ekt-1eli,1elk-1em2,1em4-1em5,1em7-1eml,1emo-1en1,1eo0-1ere,1err-1esz,1etc-1euw,1eve-1evf,1f28-1f30,1f34-1f4g,1f4x-1f5n,1f5s-1f6r,1f71-1f7u,1f80-1f91,1f9c-1fa5,1fa8-1fb7,1fbc-1fbj,1fbl-1fbp,1fcw-1fh9,1fhc-1fhl,1fhs-1fir,1fiw-1fjv,1fk0-1fl3,1flc-1fmr,1fn4-1fne,1fng-1fnu,1fnw-1fo2,1fo4-1fo5,1fo7-1foh,1foj-1fox,1foz-1fp5,1fp7-1fp8,1fr4-1fzq,1g00-1g0l,1g0w-1g13,1g1s-1g1x,1g1z-1g34,1g36-1g3e,1g5c-1g5h,1g5k-1g5k,1g5m-1g6t,1g6v-1g6w,1g70-1g70,1g73-1g7p,1g7s-1g8m,1g8p-1g9q,1g9z-1ga7,1gbk-1gc2,1gc4-1gc5,1gcb-1gd7,1gdc-1ge1,1gg0-1ghj,1gho-1gi7,1gia-1gjk,1gk0-1gk3,1gk5-1gk7,1gk9-1gl1,1glc-1glk,1gm8-1gn2,1gn4-1gnz,1gow-1gp3,1gp5-1gpw,1gq3-1gq7,1gqo-1gs5,1gsg-1gt1,1gt4-1gtu,1gu0-1gup,1gvd-1gvj,1gxs-1gzs,1h1c-1h2q,1h34-1h4i,1h4q-1h5v,1h68-1h6h,1heo-1hfi,1hfk-1hgp,1hgw-1hgx,1hj4-1hk7,1hkg-1hl1,1hld-1hlg,1hm8-1hmp,1ho0-1hor,1hpc-1hpy,1hqb-1hrr,1hsi-1htb,1htd-1hte,1hth-1hth,1htv-1hv3,1hw0-1hwo,1hww-1hx5,1hxf-1hye,1hyu-1hz3,1hz8-1hz8,1hzb-1hzb,1hzk-1i0i,1i0m-1i0m,1i0z-1i2a,1i2p-1i2s,1i34-1i3e,1i3g-1i3g,1i3l-1i44,1i4g-1i4x,1i4z-1i5n,1i67-1i68,1i80-1i86,1i88-1i88,1i8a-1i8d,1i8f-1i8t,1i8v-1i94,1i9c-1iam,1ib4-1ibd,1ibp-1ibw,1ibz-1ic0,1ic3-1ico,1icq-1icw,1icy-1icz,1id1-1id5,1id9-1id9,1ids-1ids,1ie5-1ie9,1iio-1ik4,1ikn-1ikq,1ikw-1il5,1ilb-1ild,1im8-1inj,1io4-1io5,1io7-1io7,1iog-1iop,1itc-1ium,1ivs-1ivv,1iww-1iy7,1iys-1iys,1iz4-1izd,1j0g-1j1m,1j20-1j20,1j28-1j2h,1j40-1j4q,1j5c-1j5n,1j5s-1j5y,1jb4-1jcb,1jfk-1jhu,1ji7-1jie,1jih-1jih,1jik-1jir,1jit-1jiu,1jiw-1jjj,1jjz-1jjz,1jk1-1jk1,1jkg-1jkp,1jmo-1jmv,1jmy-1jo0,1joh-1joh,1joj-1joj,1jpc-1jpc,1jpn-1jqq,1jqy-1jqy,1jrk-1jrk,1jrw-1jt5,1jtp-1jtp,1ju8-1jw8,1k3k-1k3s,1k3u-1k4u,1k5c-1k5c,1k5s-1k6k,1k6q-1k7j,1kao-1kau,1kaw-1kax,1kaz-1kc0,1kcm-1kcm,1kcw-1kd5,1kdc-1kdh,1kdj-1kdk,1kdm-1keh,1kew-1kew,1kf4-1kfd,1ko0-1koi,1koy-1koy,1kp0-1kpc,1kpe-1kqb,1kr4-1krd,1kts-1kts,1ku8-1kus,1kw0-1lll,1log-1lri,1ls0-1lxf,1nyo-1o1c,1o1s-1ovj,1ow1-1ow6,1s00-1sg6,1z40-1zjs,1zk0-1zku,1zkw-1zl5,1zlc-1zni,1znk-1znt,1zo0-1zot,1zpc-1zqn,1zr4-1zr7,1zrk-1zrt,1zrv-1zs1,1zs3-1zsn,1zst-1ztb,20cg-20eu,20hs-20ju,20k0-20k0,20lv-20m7,20o0-20o1,20o3-20o3,20ow-25fb,25fk-26dx,26f4-26fc,2dbk-2dbn,2dbp-2dbv,2dbx-2dby,2dc0-2dk2,2dki-2dki,2dlc-2dle,2dlh-2dlh,2dlw-2dlz,2dm8-2dx7,2fpc-2fsa,2fsg-2fss,2fsw-2ft4,2ftc-2ftl,2k74-2k7n,2k80-2k8j,2kbk-2kc8,2kg0-2kic,2kie-2kkc,2kke-2kkf,2kki-2kki,2kkl-2kkm,2kkp-2kks,2kku-2kl5,2kl7-2kl7,2kl9-2klf,2klh-2kn9,2knb-2kne,2knh-2kno,2knq-2knw,2kny-2kop,2kor-2kou,2kow-2kp0,2kp2-2kp2,2kp6-2kpc,2kpe-2kyt,2kyw-2kzk,2kzm-2l0a,2l0c-2l16,2l18-2l1w,2l1y-2l2s,2l2u-2l3i,2l3k-2l4e,2l4g-2l54,2l56-2l60,2l62-2l6q,2l6s-2l6z,2l72-2l8f,2mm8-2mn2,2mn9-2mne,2muo-2mwd,2n0g-2n1o,2n1z-2n25,2n28-2n2h,2n2m-2n2m,2nbk-2ncd,2ncw-2ne3,2ne8-2neh,2nrk-2nsb,2nsg-2nsp,2odc-2odi,2odk-2odn,2odp-2odq,2ods-2oe6,2oe8-2ojo,2ojr-2ojz,2olc-2on7,2onf-2onf,2onk-2ont,2p9t-2pbf,2pbh-2pbj,2pbl-2pbo,2pdt-2pf1,2pf3-2pfh,2pkw-2pkz,2pl1-2plr,2plt-2plu,2plw-2plw,2plz-2plz,2pm1-2pma,2pmc-2pmf,2pmh-2pmh,2pmj-2pmj,2pmq-2pmq,2pmv-2pmv,2pmx-2pmx,2pmz-2pmz,2pn1-2pn3,2pn5-2pn6,2pn8-2pn8,2pnb-2pnb,2pnd-2pnd,2pnf-2pnf,2pnh-2pnh,2pnj-2pnj,2pnl-2pnm,2pno-2pno,2pnr-2pnu,2pnw-2po2,2po4-2po7,2po9-2poc,2poe-2poe,2pog-2pop,2por-2pp7,2ppd-2ppf,2pph-2ppl,2ppn-2pq3,2q68-2q6k,2sc0-2sc9,2t4w-3q3j,3q4g-3tbt,3tc0-3ti5,3ti8-3xy9,3xyo-43q8,464g-46jh,47pc-4bii,4bio-4er3");
const MARK=ranges("lc-of,w3-w9,13l-14t,14v-14v,14x-14y,150-151,153-153,174-17e,18r-19b,19s-19s,1cm-1cs,1cv-1d0,1d3-1d4,1d6-1d9,1e9-1e9,1f4-1fu,1ie-1io,1kb-1kj,1kt-1kt,1li-1ll,1ln-1lv,1lx-1lz,1m1-1m5,1nd-1nf,1p4-1pb,1qi-1r5,1r7-1s3,1tm-1to,1tq-1u7,1u9-1uf,1uq-1ur,1vl-1vn,1x8-1x8,1xa-1xg,1xj-1xk,1xn-1xp,1xz-1xz,1ya-1yb,1z2-1z2,1z5-1z7,20s-20s,20u-20y,213-214,217-219,21d-21d,228-229,22d-22d,22p-22r,24c-24c,24e-24l,24n-24p,24r-24t,25e-25f,262-267,269-26b,27w-27w,27y-284,287-288,28b-28d,28l-28n,28y-28z,29u-29u,2bi-2bm,2bq-2bs,2bu-2bx,2c7-2c7,2dc-2dg,2f0-2f0,2f2-2f8,2fa-2fc,2fe-2fh,2fp-2fq,2g2-2g3,2gx-2gz,2ik-2ik,2im-2is,2iu-2iw,2iy-2j1,2j9-2ja,2jm-2jn,2k3-2k3,2kg-2kj,2m3-2m4,2m6-2mc,2me-2mg,2mi-2ml,2mv-2mv,2n6-2n7,2o1-2o3,2q2-2q2,2q7-2qc,2qe-2qe,2qg-2qn,2r6-2r7,2sx-2sx,2t0-2t6,2tj-2tq,2wh-2wh,2wk-2ws,2x4-2xa,2zc-2zd,305-305,307-307,309-309,30e-30f,31t-32c,32e-32f,32l-32v,32x-33w,346-346,36z-37i,386-389,38e-38g,38i-38k,38n-38t,38x-390,39e-39p,39r-39r,3a2-3a5,3tp-3tr,4k2-4k5,4ky-4l0,4lu-4lv,4mq-4mr,4ok-4pf,4pp-4pp,4qz-4r1,4r3-4r3,4ud-4ue,4vd-4vd,4yo-4yz,4z4-4zf,55j-55n,579-57i,57k-58c,58f-58f,59s-5am,5c0-5c4,5dg-5dw,5ez-5f7,5fk-5fm,5gh-5gt,5ie-5ir,5k4-5kn,5ow-5oy,5p0-5pk,5pp-5pp,5pw-5pw,5pz-5q1,5vk-5xb,6hc-6i8,8vj-8vl,8zj-8zj,928-933,9ii-9in,9ll-9lm,wvj-wvm,wvo-wvx,wwu-wwv,wz4-wz5,x6q-x6q,x6u-x6u,x6z-x6z,x7n-x7r,x7w-x7w,xa8-xa9,xbo-xc5,xcw-xdd,xdr-xdr,xeu-xf1,xfr-xg3,xhc-xhf,xir-xj4,xk5-xk5,xm1-xme,xmr-xmr,xn0-xn1,xob-xod,xps-xps,xpu-xpw,xpz-xq0,xq6-xq7,xq9-xq9,xrf-xrj,xrp-xrq,xyb-xyi,xyk-xyl,1dlq-1dlq,1e68-1e6n,1e74-1e7j,1eyl-1eyl,1f4w-1f4w,1f92-1f96,1gjl-1gjn,1gjp-1gjq,1gjw-1gjz,1gl4-1gl6,1glb-1glb,1gpx-1gpy,1h5w-1h5z,1hgr-1hgs,1hj1-1hj3,1hl2-1hlc,1hmq-1hmt,1hq8-1hqa,1hrs-1hs6,1htc-1htc,1htf-1htg,1htr-1htu,1hv4-1hve,1hvm-1hvm,1hxc-1hxe,1hyf-1hys,1hz9-1hza,1i0j-1i0j,1i0w-1i0y,1i2b-1i2o,1i2x-1i30,1i32-1i33,1i5o-1i5z,1i66-1i66,1i69-1i69,1ian-1iay,1ibk-1ibn,1id7-1id8,1ida-1idg,1idj-1idk,1idn-1idp,1idz-1idz,1iea-1ieb,1iee-1iek,1ieo-1ies,1ik5-1ikm,1ila-1ila,1ink-1io3,1iun-1iut,1iuw-1iv4,1ivw-1ivx,1iy8-1iyo,1j1n-1j1z,1j4t-1j57,1jcc-1jcq,1jjk-1jjp,1jjr-1jjs,1jjv-1jjy,1jk0-1jk0,1jk2-1jk3,1jo1-1jo7,1joa-1jog,1jok-1jok,1jpd-1jpm,1jqr-1jqx,1jqz-1jr2,1jrb-1jrb,1jrl-1jrv,1jt6-1jtl,1k4v-1k52,1k54-1k5b,1k7m-1k87,1k89-1k8m,1kc1-1kc6,1kca-1kca,1kcc-1kcd,1kcf-1kcl,1kcn-1kcn,1kei-1kem,1keo-1kep,1ker-1kev,1koj-1kom,1kow-1kox,1koz-1koz,1kqc-1kqi,1kqm-1kqq,1ow0-1ow0,1ow7-1owl,1zow-1zp0,1zqo-1zqu,20jz-20jz,20k1-20lj,20lr-20lu,20o4-20o4,20og-20oh,2ftp-2ftq,2jgg-2jhp,2jhs-2jie,2jxh-2jxl,2jxp-2jxu,2jy3-2jya,2jyd-2jyj,2jze-2jzh,2k3m-2k3o,2lmo-2lo6,2lob-2lpo,2lpx-2lpx,2lqc-2lqc,2lqz-2lr3,2lr5-2lrj,2mtc-2mti,2mtk-2mu0,2mu3-2mu9,2mub-2muc,2mue-2mui,2mxb-2mxb,2n1s-2n1y,2nce-2nce,2ne4-2ne7,2nsc-2nsf,2ok0-2ok6,2on8-2one,jo5c-jobz");
function contains(r,cp){let lo=0,hi=r.length-1;while(lo<=hi){const mid=(lo+hi)>>1,[a,b]=r[mid];if(cp<a)hi=mid-1;else if(cp>b)lo=mid+1;else return true;}return false;}
const wordKind=cp=>contains(WORD,cp)?1:contains(MARK,cp)?2:0;
// Python str.isspace() and splitlines() are intentionally not JS trim()/\s.
const SPACE=/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]$/u;
const LINE=/\r\n|[\n\r\v\f\u001c-\u001e\u0085\u2028\u2029]/u;
function sizeOf(text){
  if(typeof text!=="string"||text.length>2*MAX_CODEPOINTS)throw Error("invalid_text");
  let characters=0,utf8_bytes=0;
  for(const char of text){
    const cp=char.codePointAt(0);
    if(cp>=0xd800&&cp<=0xdfff)throw Error("invalid_text");
    characters++;utf8_bytes+=cp<0x80?1:cp<0x800?2:cp<0x10000?3:4;
    if(characters>MAX_CODEPOINTS||utf8_bytes>MAX_UTF8_BYTES)throw Error("invalid_text");
  }
  return {characters,utf8_bytes};
}
function analyzeText(text){
  const counts=sizeOf(text);
  let words=0,non_whitespace_characters=0,inWord=false;
  for(const char of text){
    if(!SPACE.test(char))non_whitespace_characters++;
    const kind=wordKind(char.codePointAt(0));
    if(kind===1){if(!inWord)words++;inWord=true;}else if(kind!==2)inWord=false;
  }
  const lines=text?text.split(LINE):[];
  if(lines.length&&lines[lines.length-1]==="")lines.pop();
  let blank_lines=0,longest_line_characters=0;
  for(const line of lines){
    let blank=true,length=0;
    for(const char of line){length++;if(!SPACE.test(char))blank=false;}
    if(blank)blank_lines++;
    longest_line_characters=Math.max(longest_line_characters,length);
  }
  return {...counts,non_whitespace_characters,words,lines:lines.length,blank_lines,longest_line_characters};
}
const FIELDS=[
  ["characters","Символы"],["utf8_bytes","Байты UTF-8"],["non_whitespace_characters","Без пробельных"],["words","Слова"],
  ["lines","Строки"],["blank_lines","Пустые строки"],["longest_line_characters","Длина самой длинной строки"]
];
class TextStatsPanel{
  constructor({get,element,active}){
    this.get=get;this.element=element;this.active=active;this.opened=false;
    get("textStatsOpen").addEventListener("click",()=>this.open());
    get("textStatsClose").addEventListener("click",()=>{const was=this.opened;this.close();if(was&&this.active())get("textStatsOpen").focus?.();});
    get("textStatsInput").addEventListener("input",()=>this.changed());
    get("textStatsCalculate").addEventListener("click",()=>this.calculate());
    get("textStatsClear").addEventListener("click",()=>{if(this.opened&&this.active()){this.clear();get("textStatsInput").focus?.();}});
  }
  clearResult(){const node=this.get("textStatsResult");node.replaceChildren();node.hidden=true;}
  clear(){this.get("textStatsInput").value="";this.clearResult();this.get("textStatsStatus").textContent="";}
  open(){
    if(!this.active()||this.opened)return;
    this.clear();this.opened=true;
    this.get("textStatsPanel").hidden=false;this.get("textStatsOpen").setAttribute("aria-expanded","true");
    this.get("textStatsTitle").focus?.({preventScroll:true});
  }
  close(){
    this.opened=false;this.clear();
    this.get("textStatsPanel").hidden=true;this.get("textStatsOpen").setAttribute("aria-expanded","false");
  }
  changed(){
    this.clearResult();this.get("textStatsStatus").textContent="";
    if(!this.opened||!this.active()){this.close();return;}
    try{sizeOf(this.get("textStatsInput").value);}
    catch(_){this.get("textStatsInput").value="";this.get("textStatsStatus").textContent="Текст превышает лимит или содержит недопустимые символы. Поле очищено.";}
  }
  calculate(){
    if(!this.opened||!this.active()){this.close();return;}
    this.clearResult();
    const status=this.get("textStatsStatus");
    let values;
    try{values=analyzeText(this.get("textStatsInput").value);}
    catch(_){this.get("textStatsInput").value="";status.textContent="Текст превышает лимит или содержит недопустимые символы. Поле очищено.";return;}
    const result=this.get("textStatsResult");
    for(const [key,label] of FIELDS){
      const tile=this.element("article"),name=this.element("small"),value=this.element("b");
      name.textContent=label;value.textContent=String(values[key]);value.setAttribute("data-stat",key);
      tile.append(name,value);result.append(tile);
    }
    result.hidden=false;status.textContent="Подсчёт выполнен только на устройстве.";
  }
}
const api={MAX_CODEPOINTS,MAX_UTF8_BYTES,UNICODE_VERSION,wordKind,analyzeText,TextStatsPanel};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
else root.K01TextStats=api;
})(typeof window!=="undefined"?window:globalThis);
