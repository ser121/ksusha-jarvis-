"""Private metadata-only ledger artifact for two exact staged chat copies.

No new runtime schema, source text, database output, merge, or activation.
"""
import hashlib
import hmac
import json
from pathlib import Path
import sys

from . import chat_export_draft as draft
from . import chat_export_reconcile as reconciliation
from . import chat_export_union as union

PROFILE='chatgpt-offline-chat-provenance-ledger-v1'
MAX_ARTIFACT_BYTES=1024*1024


def require(ok):
    if not ok:
        raise ValueError('Offline chat provenance ledger refused')


def prepare(left_path,right_path,left_sha,right_sha,*,confirm=False):
    require(confirm is True and all(type(value) is str and draft.DIGEST.fullmatch(value) is not None
                                   for value in (left_sha,right_sha)))
    paths=(Path(left_path),Path(right_path));expected=(left_sha,right_sha)
    identities=[reconciliation.path_identity(path) for path in paths]
    require(identities[0][:2]!=identities[1][:2] and not reconciliation._alias(*paths))
    for path,identity,sha in zip(paths,identities,expected):
        require(hmac.compare_digest(reconciliation.fingerprint(path,identity),sha))
    (left,lp),(right,rp)=[reconciliation.inventory(path,include_provenance=True) for path in paths]
    # Never infer branch relationships, even when shared conversation UUIDs
    # have disjoint message identifiers. Duplicate IDs require exact binding.
    lc,rc=union.by_conversation(left),union.by_conversation(right)
    require(all(lc[cid]==rc[cid] for cid in lc.keys()&rc.keys()))
    shared=left.keys()&right.keys()
    require(all(left[mid]==right[mid] for mid in shared))
    require(0<len(left.keys()|right.keys())<=union.MAX_UNION_MESSAGES)
    groups={}
    for records,provenance,copy_sha in ((left,lp,left_sha),(right,rp,right_sha)):
        draft_sha=provenance['reviewed_draft_sha256']
        entries=[{'source_message_id':mid,'source_conversation_id':cid,'exact_record_sha256':digest}
                 for mid,(cid,digest) in sorted(records.items())]
        if draft_sha in groups:
            existing=groups[draft_sha]
            require(existing['original_draft']==provenance and existing['messages']==entries)
            existing['reviewed_copy_sha256'].append(copy_sha)
        else:
            groups[draft_sha]={'original_draft':provenance,'reviewed_copy_sha256':[copy_sha],'messages':entries}
    # A message must belong to exactly one original draft group. Since exact
    # record digest includes original draft binding, shared different groups
    # cannot be considered identical; reject any remaining ambiguity.
    seen=set()
    for group in groups.values():
        group['reviewed_copy_sha256'].sort()
        for entry in group['messages']:
            mid=entry['source_message_id'];require(mid not in seen);seen.add(mid)
    require(len(seen)==len(left.keys()|right.keys()))
    artifact={'profile':PROFILE,'privacy':'private_metadata_identifiers',
              'reviewed_copy_sha256':sorted(expected),'drafts':[groups[key] for key in sorted(groups)],
              'source_origin_verified':False,'writes_performed':False,'live_merge_performed':False,
              'materialization_supported':False}
    encoded=draft.canonical(artifact)
    require(len(encoded)<=MAX_ARTIFACT_BYTES)
    for path,identity,sha in zip(paths,identities,expected):
        require(hmac.compare_digest(reconciliation.fingerprint(path,identity),sha))
    review={'profile':PROFILE,'mode':'review_counts_only','source_copy_count':2,
            'original_draft_count':len(groups),'unique_message_count':len(seen),'identical_message_count':len(shared),
            'artifact_sha256':hashlib.sha256(encoded).hexdigest(),'writes_performed':False,
            'source_origin_verified':False,'materialization_supported':False,'live_merge_performed':False}
    return review,encoded


def review(left,right,left_sha,right_sha,*,confirm=False):
    return prepare(left,right,left_sha,right_sha,confirm=confirm)[0]


def emit(left,right,left_sha,right_sha,expected_artifact_sha,*,confirm=False,confirm_private_identifiers=False):
    require(confirm_private_identifiers is True and type(expected_artifact_sha) is str and
            draft.DIGEST.fullmatch(expected_artifact_sha) is not None)
    receipt,encoded=prepare(left,right,left_sha,right_sha,confirm=confirm)
    require(hmac.compare_digest(receipt['artifact_sha256'],expected_artifact_sha))
    return encoded


def main(argv=None):
    parser=draft.QuietParser(description='Offline private metadata ledger, no import or database output.')
    parser.add_argument('--left',required=True);parser.add_argument('--right',required=True)
    parser.add_argument('--left-sha256',required=True);parser.add_argument('--right-sha256',required=True)
    parser.add_argument('--confirm-offline-copies',action='store_true')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--review',action='store_true');mode.add_argument('--emit-private-ledger',action='store_true')
    parser.add_argument('--expected-artifact-sha256');parser.add_argument('--confirm-private-identifiers',action='store_true')
    args=parser.parse_args(argv)
    try:
        common=(args.left,args.right,args.left_sha256,args.right_sha256)
        if args.review:
            require(args.expected_artifact_sha256 is None and not args.confirm_private_identifiers)
            output=draft.canonical(review(*common,confirm=args.confirm_offline_copies))
        else:
            output=emit(*common,args.expected_artifact_sha256,confirm=args.confirm_offline_copies,
                        confirm_private_identifiers=args.confirm_private_identifiers)
    except Exception:
        print('Offline chat provenance ledger refused',file=sys.stderr);return 2
    sys.stdout.buffer.write(output);return 0


if __name__=='__main__':raise SystemExit(main())
