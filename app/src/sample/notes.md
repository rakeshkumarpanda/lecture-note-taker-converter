# Binary search

*Sample notes from an example lecture, to show what the app makes*

## Overview

- Binary search finds an item in a **sorted** list by cutting the list in half again and again.
- It is very fast. A list of one million items needs at most 20 checks.
- It works only when the list is in order. If it is not, sort it first or use a simple search.
- The same idea helps with other problems, such as finding the first bad version of a program.

## Concept map

```mermaid
flowchart LR
  A["Sorted list"] --> B["Check the middle"]
  B --> C["Drop half"]
  C --> D["At most log2(n) + 1 checks"]
  C --> E["Common mistakes"]
```

## Moments you marked

- 12:40: Exam hint: why the list must be sorted

## Your questions

You typed these during the lecture. Press a question number to jump to its answer.

- [Question 1](#my-question-1) at 09:15: What if the item is not in the list? *(covered in the lecture, under How binary search works)*

## How binary search works

![Slide 1](assets/slide_001.png)

### Key ideas

- Keep two markers, **low** and **high**. The item, if it exists, is always between them.
- Look at the middle item. If it is the one you want, stop.
- If the middle item is too small, the answer is to the right. Move **low** past the middle.
- If the middle item is too big, the answer is to the left. Move **high** before the middle.

### How and why it works

Think of finding a name in a printed phone book. You open it in the middle. If the name you want comes later, you ignore the whole first half. You do not need to look at any page in it, because the book is in order.

### Diagrams and decision trees

```mermaid
flowchart TD
  A["low = 0, high = n - 1"] --> B{"low <= high?"}
  B -->|no| F["Not in the list"]
  B -->|yes| C["mid = (low + high) // 2"]
  C --> D{"Compare list[mid] with target"}
  D -->|equal| E["Found at mid"]
  D -->|smaller| G["low = mid + 1"]
  D -->|bigger| H["high = mid - 1"]
  G --> B
  H --> B
```

### Code

```python
def binary_search(items, target):
    low, high = 0, len(items) - 1
    while low <= high:                # there is still something to check
        mid = (low + high) // 2
        if items[mid] == target:
            return mid                # found it
        if items[mid] < target:
            low = mid + 1             # drop the left half
        else:
            high = mid - 1            # drop the right half
    return -1                         # not in the list
```

### Questions from the lecture

**Student asked:** Why do we write `mid + 1` and not just `mid`?

**Teacher said:** We have already checked the middle item, so we can leave it out.

**Fuller answer:** It also keeps the search from getting stuck. Say `low = 3` and `high = 4`. Then `mid = 3`. If we set `low = mid`, then `low` stays at 3 and the loop never ends. With `mid + 1`, the range always gets smaller, so the search must stop.

### Worked problems

Find 23 in the list `[4, 9, 15, 23, 42, 58, 71]`.

1. There are 7 items, so `low = 0` and `high = 6`.
2. The middle is $(0 + 6) / 2 = 3$. The item at position 3 is 23.
3. This is the item we want, so the answer is position 3. It took 1 check.

Now find 58 in the same list.

1. Start with `low = 0`, `high = 6`. The middle is 3, and the item there is 23.
2. 23 is smaller than 58, so drop the left side. Now `low = 4`.
3. The middle is $(4 + 6) / 2 = 5$. The item at position 5 is 58. Found in 2 checks.

### Practice problems

1. How many checks does it take to find 71 in the list above?

<details><summary>Show solution</summary>

1. First check: position 3, which holds 23. It is too small, so `low = 4`.
2. Second check: position 5, which holds 58. It is too small, so `low = 6`.
3. Third check: position 6, which holds 71. Found.

The answer is **3 checks**.

</details>

### Your questions answered

<a id="my-question-1"></a>

**You asked at 09:15:** What if the item is not in the list?

> **Covered in the lecture.**

The search ends by itself and returns -1. Each step makes the range smaller. When `low` becomes bigger than `high`, the range is empty, so there is nothing left to check. For example, a search for 10 in the list above checks 23, then 9, then 15. After that `low` is 2 and `high` is 1, so it stops.

### Section summary

- The list must be sorted.
- Check the middle, then drop the half that cannot hold the item.
- Use `mid + 1` and `mid - 1`, or the loop may never end.
- When `low > high`, the item is not in the list.

## How fast it is

### Key ideas

- Each check cuts the number of items left to at most half.
- The number of checks grows very slowly, even when the list grows a lot.

### Formulas and proofs

For a list of $n$ items, the most checks needed is

$$\lfloor \log_2 n \rfloor + 1$$

Here $n$ is the number of items, $\log_2 n$ says how many times you can halve $n$ before you reach 1, and $\lfloor\ \rfloor$ means "round down".

**Why this is true**

1. At the start there are $n$ items left.
2. After one check at most $n/2$ are left. After $k$ checks at most $n/2^k$ are left.
3. The search goes on only while at least 1 item is left, so $n/2^k \ge 1$.
4. This means $2^k \le n$, so $k \le \log_2 n$.
5. So at most $\lfloor \log_2 n \rfloor$ checks can still leave something. One more check always ends the search.

| Items in the list | Simple search, most checks | Binary search, most checks |
| --- | --- | --- |
| 10 | 10 | 4 |
| 1,000 | 1,000 | 10 |
| 1,000,000 | 1,000,000 | 20 |

### Section summary

- Binary search needs at most $\lfloor \log_2 n \rfloor + 1$ checks.
- Twice as many items means only one more check.
- The mistake to avoid: using it on a list that is not sorted.

## Formula sheet

$$\text{mid} = \left\lfloor \frac{\text{low} + \text{high}}{2} \right\rfloor$$

The middle position between the two markers.

$$\text{most checks} = \lfloor \log_2 n \rfloor + 1$$

The longest a search can take in a list of $n$ items.

## Glossary

| Term | Meaning |
| --- | --- |
| Sorted | In order, for example from small to big |
| Index | The position of an item in a list. The first position is 0 |
| Logarithm | $\log_2 n$ is how many times you can halve $n$ before you reach 1 |

## Self-test quiz

**Question 1.** A sorted list has 500 items. What is the most checks a binary search needs?

- A) 9
- B) 50
- C) 250
- D) 500

<details><summary>Show answer</summary>

**A) 9**

$\log_2 500$ is a little less than 9. Rounded down it is 8, and $8 + 1 = 9$.

</details>

**Question 2.** The middle item is bigger than the one you want. What do you do?

- A) Set `low = mid + 1`
- B) Start again
- C) Set `high = mid - 1`
- D) Stop, because it is not in the list

<details><summary>Show answer</summary>

**C) Set `high = mid - 1`**

The item can only be on the left side, so everything from the middle to the right is dropped.

</details>
