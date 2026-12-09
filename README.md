# skill-validated-gate

给 skill 目录里的 `validated` 位装一条证据链。位子谁都能自己盖，盖了要能拿出东西。

## 做什么

扫一棵目录树里的 `SKILL.md`，读 frontmatter，把「已验证」拆成三个可核对的成立条件：**有证据文件、证据没写过期时间、有可复跑的命令**。任何一条不成立就降级，判定码固定，退出码分档。

判定三档，语义卡死，不给中间地带：

| 判定 | 含义 | 退出码贡献 |
|---|---|---|
| `pass` | 声明成立，或明确标了 `validated: false` | 0 |
| `draft` | 声明了但缺证据 / 证据过期 | 1 |
| `block` | 撒谎或写坏：证据文件不存在、日期非法、命令跑挂、值不在枚举 | 2 |

规则表（`V001`–`V008` 加一条不影响判定的 `W001`）：

- `V000` 读不到 `SKILL.md`
- `V001` 没有 `---` frontmatter 围栏
- `V002` 缺 `validated` 位 → draft
- `V003` `validated: true` 却既没 `evidence` 也没 `evidence_cmd` → draft
- `V004` 声明的证据文件不存在 → block
- `V005` `validated_at` 超过 `--max-age-days`（默认 180） → draft
- `V006` 取值不在 `true/false/draft/yes/no` → block
- `V007` `validated_at` 缺失、格式错、在未来 → block
- `V008` `--run-evidence` 下 `evidence_cmd` 非零退出 → block
- `W001` `name` 与目录名不一致，只提示，不改判定

## 怎么跑

自带两个示例，一个合规一个自封，直接扫就能看出差别：

```bash
python validated_gate.py scan examples
python validated_gate.py check examples/self-declared --json
```

拿着当 CI 闸：

```bash
python validated_gate.py scan skills/ --run-evidence || exit 1
```

`--json` 出机器可读报告，`summary` 里是各档计数。`--run-evidence` 会真的按 `evidence_cmd` 起子进程（120 秒超时），默认不跑，只在验收机上开。

测试：

```bash
python -m unittest discover -s . -t .
```

25 条用例，覆盖每条规则、退出码映射、JSON 结构，以及「示例树必须被报出问题」这条自检。

## 上游

借鉴 `K-Dense-AI/scientific-agent-skills`（MIT）：它把 177 个技能逐条挂 `validated` 位，并用 `scan_skills.py` 批量扫。借鉴的是「逐条位 + 扫描脚本」这个骨架。细节和工作量对照见 `upstream.md`。

## 许可

本目录 MIT。没有搬上游代码，全部重写，所以不带上游 LICENSE 文件；上游本身是 MIT，署名见 `upstream.md`。

## 原创

上游只做到「有位子、能扫出有没有位子」，我们往前走了三步：位子必须绑证据文件和到期时间，缺证据从「通过」降成「draft」，证据跑挂直接「block」——也就是把 `validated: true` 从自封改成可证伪。
