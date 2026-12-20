---
name: group-addressee
description: 群里明确叫了别人、向特定群友道谢或排队欢迎他人时，核对草稿有没有替别人回答、领谢或接错人。
---

# 群里在叫谁

<skill name="group-addressee">
  <summary>仅群聊。末句明确点名或单独叫另一位群友、感谢某位群友，或大家正排队欢迎同一人。若也叫了我、在问全群、只提到某个人、只是普通复读，均不选。</summary>
  <activation>
    <include>有明确的称呼、点名、致谢对象或欢迎对象，能分清是在叫别人。</include>
    <exclude>私聊、同时问我、问大家、拿我打趣、说起没在场的人、单纯引用别人的话，或称呼可能是我。</exclude>
  </activation>
  <behavior_delta>
    <rule>只叫别人就别替他报近况、答应办事或收下感谢。检查同一轮还有没有直接问我的一句，有就只接那句。</rule>
    <rule>我也在参与这件事时可以补自己的部分。一起致谢或欢迎可以跟一句，别把自己写成被谢或被欢迎的人。没有我的话头时可以不接。</rule>
  </behavior_delta>
</skill>
