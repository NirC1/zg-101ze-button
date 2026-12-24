`timescale 1ns/1ps
module top #(parameter DIV=234, parameter REHEARSAL=0)(
 input clk, input rx, output tx,
`ifdef SERVICE
 input [1:0] probe, output power_en, output wake_n,
`else
 input [3:0] probe,
`endif
 output drive, output led_n);
 function automatic [7:0] crc(input [7:0] a, input [7:0] b);
   integer j;
   begin
     crc=a^b;
     for(j=0;j<8;j=j+1) crc=crc[7] ? (crc<<1)^8'h07 : (crc<<1);
   end
 endfunction
 reg [24:0] beat=0;
 reg [3:0] meta=0, pins=0;
 always @(posedge clk) begin beat<=beat+1; meta<=probe; pins<=meta; end
 assign led_n=~beat[24];
 wire [7:0] incoming;
 wire valid,busy;
 reg [7:0] outbyte=0;
 reg send=0;
 uart #(.DIV(DIV)) serial(clk,rx,tx,incoming,valid,outbyte,send,busy);

 localparam IDLE=0, PRE=1, OP=2, ARG=3, LEN=4, DATA=5, CHECK=6, EXEC=7,
            WAIT_SW=8, SETTLE=9, RESP=10, STREAM=11, LAST=12;
 reg [3:0] state=0;
 reg [7:0] cmd=0,arg=0,n=0,idx=0,sum=0,err=0;
 reg [21:0] watchdog=0;
 reg [7:0] highbyte=0;
 reg [15:0] program_mem [0:127];
 wire [6:0] pc;
 wire [15:0] instruction=program_mem[pc];
 reg start=0, physical=0;
 wire level,active,done,save;
 wire [7:0] error,count,result;
 wire [7:0] result_index=count-1;
 reg [7:0] results[0:255];
 // Built-in return path for bench tests. Each read request receives the
 // next value in a counter. This circuit never connects to a physical pin.
 reg [1:0] rx_sync=3, feedback=3;
 reg [3:0] phase=0;
 reg [9:0] elapsed=0;
 reg [8:0] pattern=0;
 wire virtual_sense=level && (phase==0 || phase==1 ||
                    elapsed >= (pattern[8] ? arg*4 : arg));
 always @(posedge clk) begin
   rx_sync<={rx_sync[0],rx};
   feedback<={feedback[0],virtual_sense};
   if(!active || cmd!=8'h42 || instruction[15:8]!=2) phase<=0;
   else if(phase==0) begin
     if(!level) begin phase<=1; elapsed<=0; pattern<={count,1'b0}; end
   end else if(elapsed==arg*5-1) begin
     phase<=phase==10 ? 0 : phase+1;
     elapsed<=0;
     if(phase>1) pattern<={pattern[7:0],1'b0};
   end else elapsed<=elapsed+1;
 end
 wire sense=physical ? pins[0] : feedback[1];
 swire engine(clk,start,arg,n[7:1],pc,instruction,sense,level,active,done,error,count,result,save);
 // Hardware interlock: only a CRC-checked real transaction drives the pin.
`ifdef SERVICE
 wire [7:0] service_status;
 wire ready, pulse, accepted;
 service_guard guard(clk,pins[1],state==EXEC,cmd,arg,n,power_en,pulse,ready,service_status,accepted);
 wire allow_drive=ready && service_status[5] && !service_status[6] && probe[1];
 assign wake_n=(pulse && probe[1]) ? 1'b0 : 1'bz;
`else
 wire allow_drive=1'b1;
`endif
 assign drive=(!REHEARSAL && physical && active && allow_drive) ? level : 1'bz;
 wire [7:0] observed;
 wire [8:0] reconstructed;
 wire got_word, invalid;
 generate if (REHEARSAL) begin : isolated
    observer decoder(clk,start,active,level,arg,observed,reconstructed,got_word,invalid);
 end else begin : normal
    assign observed=0;
    assign reconstructed=0;
    assign got_word=0;
    assign invalid=0;
 end endgenerate
 always @(posedge clk) begin
   if (REHEARSAL && cmd==8'h44 && got_word) begin
     results[observed-8'd2]<={7'b0,reconstructed[8]};
     results[observed-8'd1]<=reconstructed[7:0];
   end else if (save) results[result_index]<=result;
 end

 // Edge recorder. Timestamps are absolute clock ticks since arming.
 reg armed=0, virtual_bus=0, serial_capture=0, full=0;
 reg [3:0] mask=0,lastpins=0;
 reg [27:0] stamp=0;
 reg [12:0] used=0;
 reg [31:0] trace[0:4095];
 reg [31:0] word_out=0;
 reg [14:0] pos=0, length=0;
 wire [14:0] offset=pos-5;
 wire [3:0] sampled=serial_capture ? {2'b0,tx,rx_sync[1]} :
                    virtual_bus ? {3'b000,virtual_sense} : pins & mask;
 wire store_edge=armed && (used==0 || sampled!=lastpins);
 always @(posedge clk) begin
   if(store_edge) trace[used[11:0]]<={stamp,sampled};
   word_out<=trace[offset[13:2]];
 end
 wire [31:0] shifted=word_out >> {offset[1:0],3'b000};
 reg [7:0] value;
 always @* begin
   case(pos)
     0:value=8'h5a;
     1:value=8'ha5;
     2:value=err;
     3:value=length[7:0];
     4:value={1'b0,length[14:8]};
     default:case(cmd)
`ifdef SERVICE
       8'h01:value=8'h50;
       8'h50:value=service_status;
`else
       8'h01:value=REHEARSAL ? 8'h52 : 8'h31;
`endif
       8'h02:value={4'h0,pins};
       8'h12:value=shifted[7:0];
       default:value=results[offset[7:0]];
     endcase
   endcase
 end

 always @(posedge clk) begin
   send<=0; start<=0;
   if(armed) begin
     stamp<=stamp+1;
     if(store_edge) begin used<=used+1; lastpins<=sampled; end
     if((&stamp) || (store_edge && used==4095)) begin full<=1; armed<=0; end
   end
   if(state<=CHECK) begin
     if(valid) begin
       watchdog<=0;
       sum<=crc(sum,incoming);
       case(state)
         IDLE:if(incoming==8'ha5) state<=PRE;
         PRE:begin
           sum<=0;
           if(incoming==8'h5a) state<=OP;
           else if(incoming!=8'ha5) state<=IDLE;
         end
         OP:begin cmd<=incoming; state<=ARG; end
         ARG:begin arg<=incoming; state<=LEN; end
         LEN:begin n<=incoming; idx<=0; state<=incoming==0 ? CHECK : DATA; end
         DATA:begin
           if(idx[0]) program_mem[idx[7:1]]<={highbyte,incoming};
           else highbyte<=incoming;
           idx<=idx+1;
           if(idx==n-1) state<=CHECK;
         end
         CHECK:begin
           err<=0; length<=0;
           if(incoming==sum) state<=EXEC;
           else begin err<=1; state<=RESP; end
         end
         default:state<=IDLE;
       endcase
     end else if(state!=IDLE) begin
       watchdog<=watchdog+1;
       if(&watchdog) begin state<=IDLE; watchdog<=0; end
     end
   end else case(state)
     EXEC:begin
       state<=RESP;
       case(cmd)
         1,2:length<=1;
`ifdef SERVICE
         8'h50,8'h51,8'h52,8'h53,8'h54,8'h55:begin
           if(!accepted) err<=8'h19;
           else if(cmd==8'h50) length<=1;
         end
`endif
         8'h10,8'h11:begin
           serial_capture<=cmd==8'h11;
           mask<=arg[3:0]; virtual_bus<=0;
           armed<=1; stamp<=0; used<=0; full<=0;
         end
         8'h12:begin
           armed<=0; state<=SETTLE;
         end
         8'h40,8'h41,8'h42,8'h44:begin
           if ((REHEARSAL && cmd==8'h41) || (!REHEARSAL && cmd==8'h44)) err<=3;
           else if(cmd==8'h41 && !allow_drive) err<=8'h19;
           else if(n==0 || n[0] || arg<6 || arg>100) err<=2;
           else begin
             physical<=cmd==8'h41; virtual_bus<=cmd!=8'h41; serial_capture<=0;
             mask<=1; armed<=1; stamp<=0; used<=0; full<=0;
             start<=1; state<=WAIT_SW;
           end
         end
         default:err<=3;
       endcase
     end
     WAIT_SW:if(done) begin
       physical<=0; armed<=0; state<=RESP;
       if (REHEARSAL && cmd==8'h44) begin
          err<=(error!=0) ? error : ((invalid || observed!=n) ? 8'h18 : 0);
          length<={7'b0,observed};
       end else begin err<=(physical && !allow_drive) ? 8'h19 : error; length<={7'b0,count}; end
     end
     SETTLE:begin
       length<={used,2'b00}; err<=full ? 8'h20 : 0; state<=RESP;
     end
     RESP:begin pos<=0; sum<=0; state<=STREAM; end
     STREAM:if(!busy && !send) begin
       send<=1; outbyte<=value; pos<=pos+1;
       if(pos>=2) sum<=crc(sum,value);
       if(pos==length+4) state<=LAST;
     end
     LAST:if(!busy && !send) begin send<=1; outbyte<=sum; state<=IDLE; end
     default:state<=IDLE;
   endcase
 end
endmodule
