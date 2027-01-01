# How Policy Lens learns from policy text

**Local classroom experiment · v0.9.2 · English**

The same topic models run in v0.9.3. [Philippine reference retrieval](PH-REFERENCES.md) runs after scoring. The six reference texts are outside the classifier training and evaluation data described here.

A classifier can recognize a paragraph about third parties even if it says the company *never* shares data. Policy Lens uses that result to ask Qwen to check the wording. Both Fast and Deep Scan receive the original text. They can still find concerns outside the training labels, including automatic renewal. The Qwen weights have stayed unchanged. See [PLSS](PLSS.md) for the separate evidence rules and testing procedure.

## Choosing a topic model

Use **Topic hints** in the popup before starting a scan. This setting is separate from Fast or Deep Scan. Each model can suggest up to two predefined topics. A suggestion gives Qwen no PLSS points. Selective filters suggestions only and never removes actual Qwen findings.

| Popup setting | How it works | Topic precision | Recall | Micro F1 |
| --- | --- | ---: | ---: | ---: |
| Balanced (default) | Joint TF-IDF and MiniLM classifier | 83.4% | 63.8% | 72.3% |
| Selective | Only the original and joint classifier's common suggestions | 90.5% | 54.1% | 67.8% |
| Original | Frozen v0.9.0 word model | 86.6% | 55.5% | 67.7% |

On the 2,032 previously used English test passages, Balanced retrieved 54 more correct labels and produced 27 more extra suggestions than Original. Selective produced 19 fewer extra suggestions and missed 9 more annotations. Selective was added after the comparison and is exploratory. These figures measure agreement with topic annotations. They cannot establish improvements in risk detection, scores, multilingual coverage or Philippine policy analysis. The same test set has been viewed before and a new independent site-level evaluation is needed.

### Model selection

All candidates reuse the training vocabulary, the training and evaluation splits and the two-topic cap. The word model uses new thresholds. The semantic candidate uses MiniLM features for router and topic decisions. It retains a minimum known-word check and the original cluster priority. The hybrid combines sparse word features with the 384-dimensional unit vectors from a frozen [Ollama MiniLM encoder](https://ollama.com/library/all-minilm:22m). Long inputs are divided into segments of at most 1,100 characters, then normalized and averaged. Only words and embeddings from training passages are used to fit the classifiers.

On validation data the script searches for per-label thresholds across F-beta weights and precision floors, requiring at least three correct suggestions per enabled label. It optimizes micro F1 with a preference for configurations reaching 84% validation precision. It checks three embedding scales, then requires at least a 0.005 F1 improvement to select a model that needs an extra request. It chose the hybrid at scale 0.5 and a tuned lexical fallback. Validation precision was 84.4%, and test precision was 83.4%. Embeddings alone had 39.1% test F1. The tuned lexical fallback had 70.2%.

The extension displays the model actually used. The backend checks the base artifact hash and the local embedding model digest. If MiniLM is missing or unavailable, Balanced falls back to tuned TF-IDF and Selective uses Original. After a MiniLM failure there is a one-minute cooldown. Without the upgrade file, Original is used. If the base file is missing, Qwen continues without hints. Original makes no encoder calls. The app uses the loopback Ollama service for live predictions, with no persistent passage cache. The optional training cache is separate. The embedding step can increase scan time, especially on low-memory GPUs.

## Original word model

1. **Cleaning.** Keep the official [LexGLUE UNFAIR-ToS](https://huggingface.co/datasets/coastalcph/lex_glue/tree/main/unfair_tos) splits. Split [OPP-115](https://www.usableprivacy.org/data/) by a stable hash of the policy identifier into 81 training, 17 validation and 17 test policies. Count each annotator only once per category. Require two distinct annotators. Keep negative terms sentences and OPP's Other as background for the target labels.
2. **Overlap checks.** Normalize a separate copy using Unicode NFKC, common markup removal, whitespace cleanup and heuristic contact replacement. Preserve the original scan for quote verification. Remove repeated token sequences, conflicting copies within a split and held-out passages with at least 80% Jaccard similarity on five-word sequences to earlier splits. One-character words do not enter the features. Related clauses can still survive. UNFAIR-ToS sentence records lack site identifiers here.
3. **Supervised learning.** Fit a shared TF-IDF vocabulary on training text only, with up to 12,000 unigrams and bigrams. A balanced logistic regression routes each section to privacy or terms. Separate balanced logistic regressions learn 8 terms labels and 9 privacy labels. Set each threshold using validation F0.5, requiring at least five true positives and 70% precision. This favors fewer misleading hints at the cost of missed topics. Class weights and selection thresholds make scores unsuitable as calibrated probabilities.
4. **Unsupervised learning.** Fit K-means without labels and compare 8, 14 and 20 groups by validation cosine silhouette. After choosing k, associate groups with topics that occur more frequently than usual in that genre on training data. An association requires at least eight local rows, four positives, a 10% local rate and 1.5 times the genre base rate. It can reorder qualified suggestions only. The two models share input features, so agreement supplies no independent confirmation.
5. **Local inference.** A standard-library reader loads compressed JSON weights from `backend/models/topics.json.gz`. At most two predefined topic phrases reach the system prompt. Cluster keywords, page text and arbitrary dataset labels cannot become instructions through this channel. Fewer than three known features means abstain. Missing or unreadable weights fall back to the existing review. Scanning never fits the model or saves text for future training.

## First evaluation

| Split | Terms | Privacy | Total |
| --- | ---: | ---: | ---: |
| Train | 5,407 | 2,656 | 8,063 |
| Validation | 2,227 | 463 | 2,690 |
| Test | 1,542 | 490 | 2,032 |

Micro scores pool all 17 targets including the disabled label. Each example uses its own source's annotations. A topic missing from that source's scheme can count as an error even if it is plausible. Topic matches measure agreement with these annotations. They cannot measure legality, Qwen accuracy, PLSS accuracy or performance on Philippine policies.

| Test procedure | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| All routed labels at 0.50 | 68.9% | 75.9% | 72.3% |
| Thresholds and two-topic cap | 86.6% | 55.5% | 67.7% |
| Same with cluster priority | 86.6% | 55.5% | 67.7% |

The original setting produced 362 correct and 56 additional suggestions across 396 passages. It missed 290 annotations. Macro F1 was 65.4%. Arbitration missed the validation gate and remains available in Qwen's own checklist. Retention had only 2 of 19 test positives recovered. The 14 groups overlapped heavily, with a test silhouette of 0.012. Clustering changed the order on one passage and produced no measured improvement in label accuracy.

**Limits.** Live scans operate on sections of up to 1,800 characters, which can mix genres. Small classes, US-focused texts and overlapping topics limit generalization. A narrow rule removes sale and sharing flags only when every sentence in the section matches a simple explicit denial. Exceptions, unusual wording and cross-section qualifications require human review. Hints can influence Qwen's interpretation. [PLSS](PLSS.md) still requires grounded quotes and metric evidence.

## Reproduce on Windows

Use an authorized local copy of the prepared PolicyLens-Corpus folder. Run from the repository root in PowerShell. Adjust `$base` to the folder containing that collection. A separate environment keeps the additional training libraries out of the server. Use a fresh output folder to preserve earlier runs.

```powershell
$base = "$HOME\Documents\ChatGPT\Master of Data Science Roadmap"
$corpus = Join-Path $base 'PolicyLens-Corpus'
$out = Join-Path $base 'PolicyLens-ML-repeat'
py -3.14 -m venv .ml-venv
$python = '.\.ml-venv\Scripts\python.exe'
& $python -m pip install -r .\ml\requirements.txt
& $python -B -X utf8 .\ml\train.py --corpus $corpus --out $out --install
& $python -B -X utf8 .\ml\audit.py --out $out
```

`train.py` reads the five JSONL files under `Browse` and `Research/sources.csv`. It runs `clean.py` first. Leave out `--install` to avoid replacing the local weights. To refresh the independent historical and context collections, use the next two commands. They supply no training labels.

```powershell
& $python -B -X utf8 .\ml\clean_context.py --corpus $corpus --out "$out\clean\context"
& $python -B -X utf8 .\ml\clean_historical.py --corpus $corpus --out "$out\clean\historical"
```

### Optional v0.9.2 comparison

First run the base training and audit above. Make sure Ollama is running. These commands use the same `$out` as the base run and write separate results under `benchmark-092`. They fit the classifiers locally and leave the original artifact intact.

```powershell
ollama pull all-minilm:22m
$comparison = Join-Path $out 'benchmark-092'
& $python -B -X utf8 .\ml\encode.py --clean "$out\clean" --out $comparison
& $python -B -X utf8 .\ml\benchmark.py --clean "$out\clean" --out $comparison --install
& $python -B -X utf8 .\ml\verify_profiles.py --clean "$out\clean" --out $comparison
```

`encode.py` caches training, validation and test vectors separately. `benchmark.py` saves the selected defaults before opening test labels and installs `backend/models/topics-v2.json.gz` with `--install`. `verify_profiles.py` checks every passage against the old predictions and replays the popup policies using cached embeddings. See `comparison.csv`, `popup_modes.csv`, `test_topics.csv` and `review_changes.csv`. The last file includes normalized source text. Keep weights, cache files and review tables local. Restart the service and reload the extension after installing.

Inspect `clean/audit.json`, `validation_topics.csv`, `test_topics.csv`, `clusters.csv`, `metrics.json` and `review_test.csv`. In the review file, “both” means there are missed and extra suggestions. “No target” means no annotated target and no suggestion. Keep test examples separate when improving the next version.

Restart `start.cmd` after installing weights. Reload the extension and open **Scan details** after a scan. For an independent comparison set `$env:POLICY_LENS_ML = '0'` before starting the server. Set it to `'1'` and restart to restore suggestions.

### Optional checks

Use the app environment for these tests. The last command uses local Ollama on fictional clauses. It compares hints on and off, skipping the second call where both prompts are identical. Check returned quotes, explanations and metric values manually. The `--examples` option accepts the separate fictional `examples.json` file in place of the built-in cases.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
node tests/test_topic_policy.js
.\.venv\Scripts\python.exe -B .\ml\check_scans.py --extra --out "$out\comparison.json"
```

## Source credit and limits

Credit Wilson et al. for OPP-115, Lippi et al. for UNFAIR-ToS and Chalkidis et al. for LexGLUE. See `source_scope.csv` for source links and conditions copied from the collection. Retain the source notices. Keep data, review tables and derived weights local for this research project. Verify reuse rights before sharing, deployment or commercial use. Heuristic contact masking does not guarantee anonymity. No regulator decisions, breach notifications, URLs, C3PA spans, historical documents or fictional examples were used as training targets.
