# ONYX DiscFrame V1 — AI 電影製作百科與實機工程守則

> 本文件收錄 ONYX DiscFrame V1 的本機影音、硬體自適應、3D/WebGL 管線、授權邊界與防靜態驗收實務準則，作為 Agent 在規劃與實機排除故障時的權威參考。

ONYX DiscFrame V1｜AI 電影製作大百科
研究整理日期：2026-12-18｜繁體中文｜UTF-8
用途：供 AI Agent 閱讀、選擇與調用既有工具的知識教材；不是新增軟體的施工規格。

【01 製片原則】
先確認影片目的、觀眾、長度、畫幅、風格、預算、授權與硬體。零付費指不新增付費服務，不代表沒有電力、時間、磁碟成本。沒有適合的引擎時應報告缺口，不得以靜態圖片輪播冒充動態電影。藝術選擇由劇本決定，而非工具決定。保留 V1 名稱，不因知識補充增加產品版本。

【02 劇本與敘事】
Logline：主角＋目標＋障礙＋代價。每場戲需要目的、衝突與狀態改變。每鏡只承擔清楚的敘事任務：建立空間、交代動作、揭露資訊、表達反應或推進情緒。短影音可採 0–3 秒鉤子、3–12 秒建立問題、12–25 秒升級、25–35 秒反轉、末尾收束；依題材調整。先寫無對白版本檢查視覺是否足以傳意。避免以旁白重複畫面已交代的資訊。

【03 前期製作】
建立角色聖經：正側背面、表情、身材比例、服裝材質、道具、聲音與不可變特徵。建立場景聖經：平面圖、門窗、光源方向、地標、人物路徑、時間與天氣。建立風格板：色彩、材質、構圖、焦段、光線、節奏。分鏡是構圖草案；animatic 是帶時間與暫用聲音的動態預演，兩者都不是正式成片。先以低解析預演確認敘事，再投入高品質渲染。

【04 攝影語言】
ELS 極遠景：環境與規模；WS 遠景：空間及完整動作；MS 中景：互動與手勢；MCU 中近景：表演；CU 特寫：情緒與資訊；ECU 大特寫：細節。OTS 過肩：對話關係；POV 主觀：角色所見；Insert 插入：關鍵物件；Reaction 反應：讓事件產生情緒後果。高角度可削弱主體，低角度可強化存在感，但意義依上下文決定。構圖使用視線空間、頭部留白、前中後景、引導線、負空間與遮擋。避免每鏡都置中、都特寫或都使用相同焦段。
焦段以全片幅等效作為溝通基準：24mm 廣角環境、35mm 空間與人物、50mm 自然中景、85mm 人像特寫；透視主要取決於攝影機位置，不是焦段本身。景深受光圈、距離、焦段與感光面影響。Rack focus 轉移焦點可揭露資訊。

【05 運鏡與動作】
Pan 水平搖鏡；Tilt 垂直搖鏡；Dolly 攝影機前後移；Truck 橫移；Tracking 跟拍；Orbit 環繞；Crane 升降；Zoom 改變焦距；Dolly zoom 同時反向調整距離與焦距。每次運鏡指定起點、終點、方向、速度、加減速與動機。固定鏡頭也能是電影，只要表演、環境或敘事需要如此。不要把數位縮放誤稱為真實攝影機位移。主體動作需有準備、施力、接觸、反作用、停止與後續反應。布料、頭髮、液體、煙霧應與動作和環境相互影響。

【06 光線、色彩與材質】
主光建立形體，補光控制反差，輪廓光分離背景；實景光源提供可信動機。陰天柔光、窗光、路燈、霓虹各有方向與色溫。固定同場光源位置、曝光、白平衡與色彩管理。先校正鏡頭間差異，再做風格調色。避免重度 LUT 造成膚色失真或黑位堵塞。3D 材質需考慮粗糙度、金屬度、法線、透明、反射與尺度。雨夜不只是疊雨：濕地反射、雨滴接觸、衣服濕潤與人物反應才形成可信世界。

【07 連戲】
記錄每鏡開始與結束的人物位置、面向、手持物、服裝、傷痕、光源、時間、動作相位與視線。180 度軸線用於維持空間方向；跨軸可透過連續運鏡或重新建立空間合理化。30 度是避免相近角度跳切的常見經驗法則，不是硬性物理限制。動作接剪需匹配速度與相位；視線接剪需讓觀看方向對應被看物。對話正反打應保持視線、背景方向及聲音連續。生成前鎖定角色參考圖，生成後仍須逐鏡核對，不能保證百分百一致。[S03,S04]

【08 AI 生成提示詞】
先描述畫面中可見的人物、場景與構圖，再描述動作、攝影機、環境運動、光線及速度。避免同一短鏡塞入多個互斥動作。I2V 已有參考圖時，重點放在運動及變化，避免重述造成身份漂移。負面提示詞是否有效取決於模型。原創示例：Medium close-up, a courier in a yellow raincoat grips a parcel, looks toward the approaching tram, then steps backward. Rain splashes against the curb; camera remains locked, soft streetlight from frame left. Natural weight transfer. 對話生成另記錄語言、說話者、台詞、語速與情緒。不要假定模型能準確生成文字，重要文字後製合成。[S01,S02]

【09 生成模式與控制】
T2V：快速探索；I2V：從已批准首幀開始；首尾幀控制：適合明確起終狀態；V2V：保留動作或結構再轉換外觀；姿勢、深度、遮罩、光流控制：在支援的模型中約束運動與構圖；LoRA：可能改善角色或風格一致性，但需核對底模相容及授權。延長影片可用末幀接下一段，但需檢查接縫、重複幀及漂移。種子可協助重現，不保證跨模型、版本或硬體一致。每鏡保留模型、工作流、參數、種子、參考素材及輸出紀錄。

【10 開源生成工具選擇】
ComfyUI：既有節點工作流優先；透過本機 API 提交工作、追蹤狀態及取回輸出，先驗證節點、模型、工作流與版本。Wan 2.2：探索 T2V/I2V/TI2V 路線，5B 與較大模型資源需求不同；LTX：官方舊倉庫已指向 LTX-2.5，既有 2.3 工作流不要無故破壞。模型授權與程式授權分開檢查。8GB 顯存不能視為所有模型通用門檻；量化、卸載、解析度、幀數、注意力後端均影響峰值。AMD ROCm、NVIDIA CUDA、Apple Metal 的支援各自驗證，不把 CUDA 成功案例當成 AMD 成功證據。[S05,S06]

【11 Blender 電影路線】
使用現有 bpy、骨架、Action、NLA、約束、粒子、物理、Geometry Nodes、合成器與攝影機功能。從劇本建立場景，不要固定用球體和圓柱冒充人物。可匯入合法 GLB/FBX 資產；檢查尺度、座標、骨架映射、材質及貼圖路徑。全場共用角色和場景資產，分鏡只改攝影機與表演時間。角色動畫使用重心移動、腳底接觸、IK、眼神、眨眼、手勢、表情及嘴型。先 viewport 預演，再選 EEVEE 或 Cycles；GPU 裝置必須實際探測。渲染 PNG/EXR 序列可斷點續跑，再以 FFmpeg 合成。示例：blender -b scene.blend -o //frames/frame_ -F PNG -a 。命令需按實際版本與場景調整。Blender 也可輸出深度、遮罩、姿勢或預演影片供生成模型使用。不要自建完整場景編譯器作為必要條件。

【12 WebGL 與程式化動畫】
Three.js 使用場景、攝影機、燈光、材質、骨架動畫與時間軸。每幀由 t=frame/fps 決定狀態，而非依賴真實時鐘或不穩定的 requestAnimationFrame。固定亂數種子、等待字型與素材載入、明確解析度及色彩空間。HyperFrames 提供 HTML/CSS/JS 到影片的本機渲染路線，適合產品、片頭、HUD、動態資訊、2D/3D 動畫。優先使用官方技能及 CLI 文件，先確認版本、依賴、網路與遙測設定。無框架可透過既有 Chromium 自動化逐幀截圖，前提是可用的控制介面與工具。WebGL 不是寫實影片模型替代品；依美術要求決定。[S07,S08]

【13 Windows/macOS 原生能力】
Windows：先用 Get-Command ffmpeg,ffprobe,blender,node 檢查工具；Windows PowerShell 5.1 可嘗試 Add-Type -AssemblyName System.Speech，再以 SpeechSynthesizer.GetInstalledVoices() 枚舉聲音，SetOutputToWaveFile()、Speak()、Dispose() 輸出。PowerShell 7 相容性需驗證。使用 UTF-8 腳本及明確路徑；沙箱錯誤記錄退出碼、stderr、版本及最小重現，不擅自解除安全限制。Media Foundation 為原生媒體 API，不是現成影片生成器。
macOS：say -v '?' 枚舉聲音；say -v VOICE -o line.aiff '測試台詞'；afconvert -f WAVE -d LEI16 line.aiff line.wav（依本機 help 驗證）。AVFoundation 可處理媒體及語音；額外聲音可能需下載。FFmpeg、Node.js、Blender 都不是兩個系統保證內建的工具。[S09]
硬體編碼：ffmpeg -hide_banner -encoders；再實際短片測試 h264_amf、h264_nvenc、h264_qsv 或 h264_videotoolbox。列在清單不代表可成功運行。失敗時回退 libx264；編碼加速不等於 AI 生成加速。

【14 聲音製作】
對白先錄或合成，再測量實際長度安排鏡頭。每角色保持聲線、語速及情緒。音效分為同步動作、環境底噪、空間混響、設計音效；音樂支援情緒而非填滿所有空白。使用 room tone 維持剪接連續；J-cut 讓下場聲音先進，L-cut 讓前場聲音延續。對白優先可懂，背景音樂適度 ducking。保留獨立 stems：dialogue、ambience、foley、music。免費選項：系統 TTS、Audacity、Piper、合法本機素材；聲音模型、音樂與素材授權另核對。避免未授權聲音模仿。字幕以實際對白時間戳校正，繁體字型需測試。

【15 剪輯與後製】
先粗剪敘事，再精剪表演與節奏，再聲音、調色、字幕與母帶。硬切為常用基礎；溶接可表時間或情緒變化；轉場應有敘事原因。不要每鏡都使用炫技特效。匹配畫幅、幀率、像素格式、音訊取樣率及色彩標記。RIFE 類插幀可改善播放平滑度，但不能補出不存在的故事動作，亦可能產生鬼影；超解析不能保證還原真實細節。可使用 Blender VSE、Kdenlive、Shotcut、FFmpeg 等既有工具，避免重新開發剪輯器。[S10,S11]

【16 FFmpeg 實務範例】
以下命令是教材示例，未在本次研究中實跑。先確認輸入、濾鏡與編碼器。
檢查：ffprobe -v error -show_streams -show_format -of json input.mp4
圖序列：ffmpeg -framerate 24 -i frame_%04d.png -c:v libx264 -pix_fmt yuv420p output.mp4
音畫合成：ffmpeg -i video.mp4 -i mix.wav -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 192k output.mp4
響度測量：ffmpeg -i mix.wav -af loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json -f null -
上述響度只是網路影片的示例目標，依交付規格調整；正式可用兩遍 loudnorm。字幕可用 subtitles/ASS 濾鏡（需 libass 及字型）；concat demuxer 直接複製需串流參數相容，不相容時先標準化或重編碼。輸出暫存檔驗證後才替換成品，禁止覆寫唯一原始素材。[S11]

【17 品質驗收】
技術：可完整解碼、解析度/幀率/長度符合、無意外黑幀或凍結、聲音無削波、字幕可讀、無意外浮水印。藝術：劇本事件確實發生、人物有可信表演、空間清楚、鏡頭有目的、光影連續、情緒有效。動態檢查可用相鄰幀差異、光流、全域仿射補償後殘差與局部主體追蹤；雨、噪點、字幕可能造成假陽性，低動作表演可能造成假陰性。不得只靠單一閾值。對每鏡核對首中尾及完整播放，標記需要重拍的時間碼。靜止鏡頭可在有敘事理由時接受，不能以全片靜態輪播交付動態電影。

【18 Agent 選路】
先讀需求及既有工具清單；用最小測試確認引擎可用；寫劇本、角色與場景資料；逐鏡選路；先生成低成本測試鏡；核對藝術及技術；正式生成；剪輯；驗收；交付。寫實人物優先已可用的生成模型或合法實拍素材；精準空間及角色動作優先 Blender；圖形與產品動畫優先 WebGL/HyperFrames；對白與母帶使用本機語音與影音工具。缺少能力時報告最小免費補全方案、下載容量與時間，等待必要授權。不得擅自把寫實需求改成卡通，也不得默默呼叫付費 API。

【19 GitHub 競品研究】
Open Cinema Studio：角色參考、場景底圖、分鏡、首幀、LTX 動態及音訊、末幀延續、剪接與升頻。作者列出的需求為 NVIDIA 24GB 顯存；不保證其他硬體適用。[S12]
cinestudio：Blender 預演提供攝影機、人物位置及運動，再透過 ComfyUI 轉換為 AI 影片。作者列出 RTX 3070 8GB/32GB RAM 測試配置，完整模型約134GB；值得研究低顯存混合控制，但不是本次實測。[S13]
Castcut：角色參考、劇本、配音、剪接及多引擎工作流；可借鑑角色資料持久化與重拍流程。[S14]
OpenField：導演參數、首尾幀、循環、局部場景多鏡生成；可借鑑鏡頭層級控制。[S15]
HyperFrames：程式化影片與可逐幀定位的時間軸；本機開源框架與付費雲端功能應分開。[S07]

【20 原創實戰練習】
題目：雨夜最後一班車。35秒，9:16。鏡1 0–3秒 車票落入積水（鉤子）；鏡2 3–6秒 主角奔向站牌；鏡3 6–9秒 車燈逼近；鏡4 9–12秒 主角摸空口袋；鏡5 12–15秒 回望積水；鏡6 15–18秒 路人拾票；鏡7 18–21秒 路人遞票；鏡8 21–24秒 主角轉身上車；鏡9 24–28秒 車內喘息；鏡10 28–32秒 發現票是昨天的；鏡11 32–35秒 司機微笑示意坐下。維持雨衣、票券、站牌、光源、行進方向。先測鏡1、2、7 三種難度：物理、全身運動、雙人接觸。任何一鏡不合格即重拍或經批准調整劇本。這是原創練習，不是現成影片。

【21 授權、交付及安全】
記錄素材來源、作者、授權、商用條件、取得日期及修改。公開可下載不等於可商用。不要把 API key、私人照片、內部路徑或未授權素材放入公開成品。保留母帶、字幕、音軌、劇本、分鏡、來源清單及驗收紀錄。正式交付前確認影片可以在目標平台播放。所有新增依賴需最小化，不自行修改既有專案或刪除素材。

【22 來源索引】
以下 S01–S15 為本次搜尋取得的公開來源；其餘為延伸查閱入口，未逐頁核驗。正文為綜合整理及原創操作建議，並非逐字轉載。
S01 Runway Text to Video Prompting Guide https://help.runwayml.com/hc/en-us/articles/42460036199443-Text-to-Video-Prompting-Guide
S02 Google Veo 3.1 prompting https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-veo-3-1
S03 StudioBinder continuity https://www.studiobinder.com/blog/what-is-continuity-editing-in-film/
S04 Oxford continuity chapter https://doi.org/10.1093/oso/9780197567777.003.0009
S05 Wan2.2 搜尋取得的鏡像 https://github.com/moonmath-ai/Wan2.2 （上游入口另見下方）
S06 LTX official legacy and successor notice https://github.com/Lightricks/LTX-Video
S07 HyperFrames https://github.com/heygen-com/hyperframes
S08 HyperFrames skill https://github.com/heygen-com/hyperframes/blob/main/skills/hyperframes/SKILL.md
S09 Apple speech synthesis https://developer.apple.com/documentation/avfoundation/speech-synthesis
S10 Blender VSE https://docs.blender.org/manual/en/4.4/video_editing/edit/introduction.html
S11 FFmpeg filters https://ffmpeg.org/ffmpeg-filters.html
S12 https://github.com/afj176/open-cinema-studio
S13 https://github.com/MachineLearningAmateur/cinestudio
S14 https://github.com/doodersrage/castcut
S15 https://github.com/wexloops/openfield
延伸入口（待逐項查證）：
https://github.com/Wan-Video/Wan2.2
https://github.com/Lightricks/LTX-2
https://docs.comfy.org/
https://docs.blender.org/api/current/
https://threejs.org/docs/
https://chromedevtools.github.io/devtools-protocol/
https://learn.microsoft.com/en-us/windows/win32/medfound/microsoft-media-foundation-sdk
https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer
https://developer.apple.com/documentation/avfoundation
https://ffmpeg.org/documentation.html
https://docs.kdenlive.org/
https://shotcut.org/
https://www.audacityteam.org/
https://github.com/ggml-org/whisper.cpp
https://github.com/nihui/rife-ncnn-vulkan
https://github.com/leejet/stable-diffusion.cpp
https://github.com/remotion-dev/remotion （注意商用授權條件）
https://polyhaven.com/ （逐項確認素材授權）
https://www.mixamo.com/ （需確認帳號及資產使用條件）

研究限制：本次為公開網路抽樣研究，並非窮盡全網；未執行模型、GPU、原生語音或渲染命令，未驗證每個延伸入口的當前版本與授權。沒有修改 ONYX 倉庫或技能包。此教材可直接閱讀，不構成新增工程需求。
