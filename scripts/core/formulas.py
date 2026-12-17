"""Diagnostics only. Preserve visible source locations and never patch notes."""
from bisect import bisect_right
import json
from pathlib import Path
import re
import subprocess

CAUSES = dict(code="公式被行内代码包裹", spacing="行内公式首尾有空格",
              escape="疑似 LaTeX 转义损坏", braces="花括号不配对",
              environment="环境不配对", pipe="表格公式内有未转义竖线",
              katex="KaTeX 无法渲染", display="块公式未闭合")


def issue(line, column, kind, original, suggestion):
    return dict(line=line, column=column, kind=kind, original=original, suggestion=suggestion)


def repair_view(lines, findings):
    """Recover only the opening delimiter in a temporary view to avoid cascading errors."""
    for idx, row in enumerate(lines):
        if idx and lines[idx-1].endswith("$") and lines[idx-1].count("$") % 2:
            m = re.match(r"(rac\{|eq\b|abla\b|ight\\?[)}\]])", row)
            if m and "$" in row:
                prefix = {"rac":"f","eq":"n","abla":"n","ight":"r"}[re.match("[a-z]+",row)[0]]
                findings.append(issue(idx, lines[idx-1].rfind("$")+1, "escape",
                                      "$\n"+m[0], "$\\"+prefix+m[0]))
                lines[idx-1] = lines[idx-1][:-1]+" "
                lines[idx] = "$"+row
    return "\n".join(lines)


def structural(text, spans, findings):
    offsets = [0]+[m.end() for m in re.finditer("\n",text)]
    for start, tex in spans:
        def flag(pos, kind, value, hint):
            i = bisect_right(offsets, start+pos)-1
            findings.append(issue(i+1, start+pos-offsets[i]+1, kind, value, hint))
        for m in re.finditer(r"\t(o|imes|heta|ext|au|an|op|herefore|riangle|frac)(?![A-Za-z])|\x08(eta|egin|ar|ig)(?![A-Za-z])", tex):
            flag(m.start(), "escape", m[0], "\\"+("t" if m[1] else "b")+m[0][1:])
        stack = []
        for m in re.finditer(r"\\(begin|end)\{([a-zA-Z*]+)\}", tex):
            if m[1] == "begin":
                stack.append(m)
            elif not stack or stack.pop()[2] != m[2]:
                flag(m.start(),"environment",m[0],"核对 begin 与 end 的环境名和嵌套顺序")
                break
        else:
            if stack:
                flag(stack[-1].start(),"environment",stack[-1][0],"补齐环境结束标记")
        balance = 0
        for m in re.finditer(r"\\.|[{}]",tex):
            balance += (m[0] == "{") - (m[0] == "}")
            if balance < 0:
                break
        if balance:
            flag(0,"braces",tex[:80],"核对未转义的 { 和 }")
        if "\n" not in tex and "|" in tex:
            i = bisect_right(offsets,start)-1
            line = text[offsets[i]:offsets[i+1] if i+1<len(offsets) else None].strip()
            if line.lstrip("> ").startswith("|") and line.endswith("|"):
                for m in re.finditer(r"(?<!\\)\|",tex):
                    flag(m.start(),"pipe","|",r"按含义改用 \mid、\lvert 或 \rvert")
    delimiters = list(re.finditer(r"\$\$", text))
    if len(delimiters)%2:
        pos=delimiters[-1].start()
        i=bisect_right(offsets,pos)-1
        findings.append(issue(i+1,pos-offsets[i]+1,"display","$$","核对块公式起止标记"))


def render(text, spans, module):
    """Run a user-selected local KaTeX build. Notes pass via stdin, never shell arguments."""
    module = Path(module).resolve(strict=True)
    js = r"""
const katex = require(process.argv[1]);
const input = JSON.parse(require('fs').readFileSync(0,'utf8'));
const errors = [];
input.forEach(([src,displayMode],i)=>{
  try { katex.renderToString(src,{displayMode,trust:false,throwOnError:true,strict:"ignore",maxExpand:1000}); }
  catch (e) { errors.push([i,e.message.slice(0,180)]); }
});
process.stdout.write(JSON.stringify(errors));
"""
    data = [[re.sub(r"(?m)^[ \t]*(?:>[ \t]?)+", "", tex) if "\n" in tex else tex,
             text[start-2:start]=="$$"] for start,tex in spans]
    result = subprocess.run(["node","-e",js,str(module)],input=json.dumps(data),
                            capture_output=True,encoding="utf8",timeout=90)
    if result.returncode:
        raise ValueError("无法加载本地 KaTeX，请检查 Node.js 和模块文件")
    errors = []
    for idx,msg in json.loads(result.stdout):
        start,tex=spans[idx]
        errors.append(issue(text.count("\n",0,start)+1,start-text.rfind("\n",0,start),
                            "katex",tex[:80],msg))
    return errors
