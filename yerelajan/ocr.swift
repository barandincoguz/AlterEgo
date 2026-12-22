import Cocoa
import Vision
let data=FileHandle.standardInput.readDataToEndOfFile()
guard data.count<=8000000, let img=NSBitmapImageRep(data:data)?.cgImage,max(img.width,img.height)<=4096 else{exit(2)}
let req=VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.usesLanguageCorrection=false
let langs=try req.supportedRecognitionLanguages()
req.recognitionLanguages=["tr-TR","en-US"].filter{langs.contains($0)}
try VNImageRequestHandler(cgImage:img,options:[:]).perform([req])
var rows=[[String:Any]]()
for ob in (req.results ?? []).prefix(120){
 guard let x=ob.topCandidates(1).first else {continue}
 let box=ob.boundingBox
 rows.append(["text":String(x.string.prefix(240)),"confidence":x.confidence,"box":[box.minX,1-box.maxY,box.width,box.height]])
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:rows))
