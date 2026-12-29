# Contributing

Author: John Strozier. Contact: https://johnstrozier.com

The public repository is not published yet. Its address will be written here when it exists: `REPO-ADDRESS-NOT-PUBLISHED-YET`. Until then, write to https://johnstrozier.com.

## What you can send

- A new proof layer, through the layer form. You do not need to write code.
- A test result, through the test-result form, or as a pull request with the baseline and after logs.
- A hard case, through the hard-case form. A case names no real business.

## Rules

- Submit only truthful claims. Never invent a license, review, credential, mention or test result.
- Test only a site you own, or one whose owner has given written permission.
- Remove API keys, personal data and confidential client information before you send anything.
- Replace the names of other businesses in logs with placeholders such as Business A. Label every wrong claim as the AI's error.
- Say if you have a commercial connection to the layer or case you propose.
- One layer per pull request.
- Publish results that show no change, and results that are inconclusive.
- Keep a vendor's claim separate from public evidence.
- A case's pattern may use only types and properties that exist in schema.org.
- A plan or a fix-step output shared in an issue has its facts replaced with placeholders first.
- A pull request that changes a layer's rating must include the logs. A rating changes only by the rule in `spec/test-protocol.md`.

## Ratings

Each layer has two ratings, Cited and Tested. Do not change a rating in `catalog/layers.yaml` by hand. The layer pages in `layers/` are written from that file. After a change to the catalog, write the pages again with `python3 -m ai_search_schema_markup_checker.layers`.

## License

Code is MIT, copyright John Strozier (`LICENSE-CODE`). The catalog, specification, hard-case library, layer pages and skill files are CC BY 4.0 (`LICENSE-SPEC`). A contribution of a layer, a case or documentation is offered under CC BY 4.0, with credit to the contributor.
