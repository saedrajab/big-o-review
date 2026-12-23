# Contributing

Thank you for your help. You can open an issue, or fork the repository and send a pull request.

## Report a problem

Open an [issue](https://github.com/saedrajab/big-o-review/issues) with:

- the kind of problem: a false alarm, a missed problem, or an error
- the smallest code sample that shows it, without private code
- what you expected, and what the report said
- the agent and the model that you used

## Change the code

1. Fork the repository and make a branch.
2. Make one change per pull request.
3. Run the tests:

   ```bash
   python3 -m unittest discover tests
   ```

4. Open the pull request, and say what problem it solves.

The tests also run on Linux, macOS and Windows for each pull request.

Rules for the scripts:

- Use only the Python standard library. Python 3.10 must work.
- A new scanner rule needs a line in `tests/test_scan_hotspots.py` that it must find, and one that it must not find.

## Change the skill text

The evals compare the results with and without the skill. They need Claude Code, and they cost tokens:

```bash
claude plugin eval . --scaffold --allow-tools Bash Write Edit
```

If you cannot run them, say so in the pull request.
