---
name: fix-failing-test
description: Fix a failing test in this repo by changing the code under test. Use when a test fails, a check is red, or someone says "this test is broken".
---

# Fix a failing test

1. Run the one failing test: `python test_pricing.py <name>`. Read the assertion.
2. Read the function it calls. Work out what the test expects and why.
3. Change the function, not the test.
4. Run the test again, then the whole file. Paste both outputs.
