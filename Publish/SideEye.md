**SideEye**  
   
 **Building a Low-Cost Edge AI Camera with ToF Depth Sensing, from AI SoC Selection to a Depth-Aware Robotics Camera**  
   
 **Story**  
   
Robots need more than object recognition. They need to understand where objects are in physical space. SideEye explores how much perception can be achieved with inexpensive edge AI hardware by combining camera-based object detection the matrix time-of-flight sensors from ST Microelectronics VL53L7CX (8x8)  VL53L9CX  (54x42)  
   
 The project investigates camera selection, embedded AI SoC performance, sensor geometry, mechanical design, and the software needed to bring these capabilities together in a compact robotics module.  
   
 Rather than presenting only the finished hardware, this article documents the engineering trade-offs, experiments, and open-source implementation behind SideEye.  
   
 AI SOC / Camera Considerations  
   
 I considered 4 different SOC AI Camera modules for this project.  
   
 Grove Vision AI V2 (WiseEye HX6538)  
 **Dual Core ARM (400Mhz, 150Mhz),  + .05 TOPS NPU processor**
  - _Easiest to get up and running_  
- _No hardware based ISP (Image Signal Processor)_ 
- _Runs bare metal / FreeRTOS / Proprietary OS, interface via Serial / I2C_  
- _Dev support minimal, not a lot of docs on there AI processing firmware_  
- _Hard to integrate the VL53X with the Xiao processor due to lack of expansion socket._
   
**Rockchip RV1103**
_Single Core ARM (1.2 GHZ) + .5 TOPS NPU + hardware ISP + 64MB Ram_  
- Buildtoot Linux  
- 64MB sounds link a lot until you boot Linux, 4-5MB free.  
- Full CPython or C/C++ Dev, on device or cross compile.  
- Developer support OK  
   
**_MaixCAM / SG2002  / Milk-V \[Duo\] 256M_**   
 _Dual Core RISC-V  (1Ghz + 700Mhz) + 1 TOPS NPU + hardware ISP, 256M Ram_
- Cores can be separated  
- Can run bare metal (FreeRTOS) on one of the cores and Linux on the other,  
- Includes a low power 8051 processor  
- Developer support / documentation is very strong  
- Strong community support and other 3rd party vendors (Milk-V)  
   
***Kendryte K230***  
  Dual core RISC-V (1Ghz 800Mhz) 6 TOPS KPU, Hardware isp, 128M  
- Claims 6 TOPS but reviews say more like 2 TOPS  
- KPU different than NPU/TPU  
- Has a DPU depth perception processor.  
- Initial discover showed that popularity was kind of light, but later discovery showed that other major providers such as LilliGo are intergrating the K230 in their product line.  
- Can run either builld-root or bare metal FreeRTOS/Micropython  
   
   
## Findings  
   
[  
 Your own CAD render showing sensor placement, FOV geometry, and mounting structure.  
   
 Illustrative visual references only; use actual SideEye images, diagrams, and measurements in the published article.  
   
 A 30–60 second demonstration video would be especially valuable: show an object being detected, then show the measured distance changing as the object moves toward or away from the sensors.  
 **3. Recommended article structure**  
   
 I'd target approximately 2,000–3,000 words, with diagrams, tables, photos, and benchmarks breaking up the text. This is an editorial recommendation, not a Hackster requirement.](https://www.6dollarshirts.com/products/lee-ho-fooks-dragon-design "https://www.6dollarshirts.com/products/lee-ho-fooks-dragon-design")  
  
|  |  |  
| - | - |  
|   |    |  
| **Section** |  **Main purpose** |  
| **1. SideEye in Action** |  Show what the prototype actually does |  
| **2. The Engineering Challenge** |  Explain the need for low-cost, depth-aware edge vision |  
| **3. System Architecture** |  Show the complete hardware/software design |  
| **4. Camera Selection** |  Compare camera interfaces, resolution, optics, and constraints |  
| **5. AI SoC Evaluation** |  Compare tested platforms and explain the selection |  
| **6. Integrating Dual ToF Sensors** |  Discuss FOV, sensor separation, coverage, and depth association |  
| **7. Mechanical Design** |  Explain sensor alignment, CAD, printing, and mounting |  
| **8. Software Architecture** |  Explain the two repositories and system interfaces |  
| **9. Performance and Lessons Learned** |  Present measured results, limitations, and design changes |  
| **10. Build SideEye Yourself** |  BOM, assembly, flashing, configuration, and GitHub/CAD links |  
  
   
   
   
 The most important difference between this approach and a conventional tutorial is that **each major decision gets evidence, not just an explanation**.  
   
 **4. Make your engineering evaluations the centerpiece**  
   
 This is where I think SideEye can distinguish itself from many hobbyist project writeups.  
   
 **AI SoC selection**  
   
 Rather than describing each chip in paragraphs, make your evaluations comparable.  
  
|  |  |  |  |  |  
| - | - | - | - | - |  
|   |    |    |    |    |  
| **Platform** |  **Inference latency** |  **Power** |  **Camera interface** |  **Development experience** |  
| Grove Vision AI V2 |  Measured result |  Measured result |  Supported camera |  Findings |  
| MaixCAM / SG2002 |  Measured result |  Measured result |  MIPI CSI |  Findings |  
| Kendryte K230 |  Measured result |  Measured result |  MIPI CSI |  Findings |  
| RV1103 |  Measured result |  Measured result |  MIPI CSI |  Findings |  
  
   
   
   
 Only include platforms you actually evaluated, and distinguish measured results from published specifications.  
   
 The **decision criteria** are more interesting than specifications alone. Explain what mattered most: model compatibility, camera support, inference latency, power consumption, development environment, and integration complexity.  
   
 **Dual ToF integration**  
   
 This could be the most visually compelling technical section because you can demonstrate the geometry.  
   
 Conceptual dual-ToF coverage diagram; not to scale. Replace with the measured VL53L8 geometry and actual SideEye baseline.  
   
 Include comparisons at your intended operating distances, such as 30, 40, and 50 mm, with the 25 mm marble target. Show which zones respond, how accurately range is estimated, and whether camera detections can be associated with particular ToF measurements.  
   
 One important terminology distinction: two ToF sensors do not automatically constitute *stereo depth estimation*. Unless you're actually using stereo geometry to calculate depth, describe this as **dual-ToF depth sensing** or **camera/ToF sensor fusion**.  
   
 **5. Organize the two code repositories and CAD files**  
   
 I would keep **one primary Hackster project** for the complete SideEye system, with each repository documented as a separate subsystem. Avoid scattering the implementation across multiple Hackster articles unless you're developing a series.  
   
 For example:  
   
 **SideEye — Open Source Resources**  
   
 **Repository 1 — Edge Vision**  
   
 Camera initialization, model loading, object inference, and detection output.  
   
 **Repository 2 — Sensor Integration**  
   
 ToF drivers, sensor acquisition, fusion logic, and external interfaces, as applicable.  
   
 **CAD and Mechanical Designs**  
   
 Printable STL files, editable CAD source, assembly diagram, and bill of materials.  
   
 Each repository should have its own README with supported hardware, setup instructions, dependencies, and a reproducible test. You can provide a separate `docs/` directory with deeper benchmarks that would make the Hackster article too long.  
   
 Hackster has dedicated Code, CAD, Schematics, and Components sections. Use those instead of placing everything inside the Story, and cross-reference the resources from the article.  
   
 Hackster+1  
   
 **6. Five things that could make SideEye stand out**  
   
 **A working demonstration**  
   
 Video showing live camera detection synchronized with depth readings, not just a static hardware photo.  
   
 **Actual performance benchmarks**  
   
 A graph comparing inference latency across SoCs with the same model, or a chart showing distance measurement accuracy versus target position.  
   
 **A clear engineering tradeoff**  
   
 Show an option you rejected, why it initially seemed attractive, and what measurement or integration problem changed your decision.  
   
 **Reproducibility**  
   
 The exact software versions, models, configuration, CAD files, and assembly instructions needed to reproduce the demonstrated results.  
   
 **What didn't work**  
   
 A short discussion of actual problems such as I²C bottlenecks, sensor alignment, model conversion, camera interfaces, or processing latency—and how you diagnosed them.  
   
 **7. How to publish it on Hackster**  
   
 Hackster distinguishes among *Tutorial*, *Spotlight*, and *Work in Progress* through its publication settings.  
   
 Hackster.io Help Center+1  
   
 For SideEye, I'd choose **Spotlight** if your main objective is to showcase the engineering exploration and prototype, or **Tutorial** if someone can already reproduce a working implementation using the published instructions.  
   
 Choose relevant search tags such as `Edge AI`, `Computer Vision`, `Robotics`, `Time of Flight`, `Embedded Systems`, and the actual SoC and sensor products used.  
   
 You can review Hackster's [official content guidelines before publication.  
   
 **My recommendation for your publication strategy**  
   
 I would make this a **flagship SideEye article**, rather than three separate articles on camera selection, SoC selection, and depth sensors.  
   
 The complete system is what makes the work distinctive. Camera selection and SoC comparisons are valuable individually, but combining them with physical sensor integration, CAD design, and software demonstrates end-to-end engineering capability.  
   
 I'd also reserve a short **"What's Next"** section for ROS 2 integration, tracking, sensor fusion, or further robotics applications—clearly separating what works today from planned improvements.  
   
 Since part of your goal is greater visibility in embedded engineering, you could repurpose the material into three focused LinkedIn posts: the SoC evaluation, dual-ToF geometry, and the complete SideEye demonstration.  
   
 **The main editorial principle:** Lead with the demonstrated result, explain the engineering decisions, support them with measured data, and finish with everything needed to reproduce the build. That's a stronger format for SideEye than a chronological development diary.](https://www.hackster.io/guidelines?utm_source=chatgpt.com "https://www.hackster.io/guidelines?utm_source=chatgpt.com")  
