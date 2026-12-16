import Foundation
import AVFoundation
import AppKit
let out=URL(fileURLWithPath:CommandLine.arguments[1])
let writer=try AVAssetWriter(outputURL:out,fileType:.mp4)
let input=AVAssetWriterInput(mediaType:.video,outputSettings:[AVVideoCodecKey:AVVideoCodecType.h264,AVVideoWidthKey:1280,AVVideoHeightKey:720])
let adaptor=AVAssetWriterInputPixelBufferAdaptor(assetWriterInput:input,sourcePixelBufferAttributes:[kCVPixelBufferPixelFormatTypeKey as String:kCVPixelFormatType_32ARGB,kCVPixelBufferWidthKey as String:1280,kCVPixelBufferHeightKey as String:720])
writer.add(input);writer.startWriting();writer.startSession(atSourceTime:.zero)
for i in 0..<96 {
 while !input.isReadyForMoreMediaData {Thread.sleep(forTimeInterval:0.002)}
 var buffer:CVPixelBuffer?;CVPixelBufferPoolCreatePixelBuffer(nil,adaptor.pixelBufferPool!,&buffer)
 let b=buffer!;CVPixelBufferLockBaseAddress(b,[])
 let ctx=CGContext(data:CVPixelBufferGetBaseAddress(b),width:1280,height:720,bitsPerComponent:8,bytesPerRow:CVPixelBufferGetBytesPerRow(b),space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.noneSkipFirst.rawValue)!
 ctx.setFillColor(CGColor(red:0.043,green:0.063,blue:0.082,alpha:1));ctx.fill(CGRect(x:0,y:0,width:1280,height:720))
 NSGraphicsContext.saveGraphicsState();NSGraphicsContext.current=NSGraphicsContext(cgContext:ctx,flipped:false)
 let attrs:[NSAttributedString.Key:Any]=[.font:NSFont.systemFont(ofSize:26,weight:.semibold),.foregroundColor:NSColor(white:0.92,alpha:1)]
 ("APEX  /  ENGINEERING" as NSString).draw(at:NSPoint(x:90,y:590),withAttributes:attrs)
 ("Analyse the race." as NSString).draw(at:NSPoint(x:90,y:145),withAttributes:[.font:NSFont.systemFont(ofSize:46,weight:.medium),.foregroundColor:NSColor(white:0.92,alpha:min(1,Double(i)/24))])
 ("ORIGINAL MOTION STUDY · SYNTHETIC TRACE" as NSString).draw(at:NSPoint(x:90,y:95),withAttributes:[.font:NSFont.systemFont(ofSize:13),.foregroundColor:NSColor.gray])
 NSGraphicsContext.restoreGraphicsState()
 ctx.setStrokeColor(CGColor(red:0.37,green:0.85,blue:0.82,alpha:1));ctx.setLineWidth(2)
 let count=min(1000,Int(Double(i)/60*1000));ctx.move(to:CGPoint(x:90,y:390))
 for j in 0...max(1,count) {let x=Double(j);let y=390-120*exp(-pow((x-350)/95,2))-85*exp(-pow((x-760)/105,2));ctx.addLine(to:CGPoint(x:90+x,y:y))};ctx.strokePath()
 CVPixelBufferUnlockBaseAddress(b,[]);adaptor.append(b,withPresentationTime:CMTime(value:Int64(i),timescale:24))
}
input.markAsFinished();let sem=DispatchSemaphore(value:0);writer.finishWriting{sem.signal()};sem.wait();print("status",writer.status.rawValue,writer.error as Any)
