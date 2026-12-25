"""Read-only manifest preflight for a potential multi-draft chat union.

The current v1 staged profile has a single reconstructed original draft binding.
A multi-source union cannot be safely represented in that format; never write it.
"""
import hashlib
import hmac
import json
from pathlib import Path
import sys

from . import chat_export_draft as draft
from . import chat_export_reconcile as reconciliation
from . import chat_export_stage as stage

PROFILE='chatgpt-offline-chat-union-preflight-v1'
MAX_UNION_MESSAGES=2*stage.MAX_MESSAGES


def require(ok):
    if not ok:
        raise ValueError('Offline chat union preflight refused')


def by_conversation(records):
    groups={}
    for mid,(cid,digest) in records.items():
        groups.setdefault(cid,{})[mid]=digest
    return groups


def union_preflight(left_path,right_path,left_sha,right_sha,*,confirm=False):
    require(confirm is True and all(type(value) is str and draft.DIGEST.fullmatch(value) is not None
                                   for value in (left_sha,right_sha)))
    paths=(Path(left_path),Path(right_path));expected=(left_sha,right_sha)
    identities=[reconciliation.path_identity(path) for path in paths]
    require(identities[0][:2]!=identities[1][:2] and not reconciliation._alias(*paths))
    for path,identity,sha in zip(paths,identities,expected):
        require(hmac.compare_digest(reconciliation.fingerprint(path,identity),sha))
    left,right=[reconciliation.inventory(path) for path in paths]
    # Reject divergent copies of even a shared conversation with disjoint
    # message IDs. It is not safe to guess sequence or branch relationships.
    lc,rc=by_conversation(left),by_conversation(right)
    require(all(lc[cid]==rc[cid] for cid in lc.keys()&rc.keys()))
    shared=left.keys()&right.keys()
    require(all(left[mid]==right[mid] for mid in shared))
    union={**left,**right}
    require(0<len(union)<=MAX_UNION_MESSAGES)
    # Canonical per-record digest manifest stays in memory; emit only its hash
    # and counts. No record UUID, text, provenance or path is printed.
    binding={'profile':PROFILE,'reviewed_copy_sha256':sorted(expected),
             'records':[{'source_message_id':mid,'source_conversation_id':cid,'exact_record_sha256':digest}
                        for mid,(cid,digest) in sorted(union.items())]}
    manifest_sha=hashlib.sha256(draft.canonical(binding)).hexdigest()
    for path,identity,sha in zip(paths,identities,expected):
        require(hmac.compare_digest(reconciliation.fingerprint(path,identity),sha))
    return {'profile':PROFILE,'left_count':len(left),'right_count':len(right),
            'left_only':len(left.keys()-right.keys()),'right_only':len(right.keys()-left.keys()),
            'identical':len(shared),'union_count':len(union),'conflicting':0,
            'union_manifest_sha256':manifest_sha,'materialization_supported':False,
            'requires_multi_draft_schema':left!=right,'writes_performed':False,
            'source_origin_verified':False,'live_merge_performed':False}


def main(argv=None):
    parser=draft.QuietParser(description='Read-only offline union manifest; no database output or merge.')
    parser.add_argument('--left',required=True);parser.add_argument('--right',required=True)
    parser.add_argument('--left-sha256',required=True);parser.add_argument('--right-sha256',required=True)
    parser.add_argument('--confirm-offline-union-preflight',action='store_true')
    args=parser.parse_args(argv)
    try:
        result=union_preflight(args.left,args.right,args.left_sha256,args.right_sha256,
                               confirm=args.confirm_offline_union_preflight)
    except Exception:
        print('Offline chat union preflight refused',file=sys.stderr);return 2
    print(json.dumps(result,sort_keys=True,separators=(',',':')));return 0


if __name__=='__main__':raise SystemExit(main())
